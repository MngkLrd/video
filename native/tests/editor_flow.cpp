// Optional Qt Test driver. Compiled only with CLIPPER_EDITOR_QA.
// Runs against the real Rust-launched app, isolated data and a 30 s A/V fixture.
#include <QGuiApplication>
#include <QQmlContext>
#include <QQmlExpression>
#include <QQuickWindow>
#include <QQuickItem>
#include <QTimer>
#include <QVideoSink>
#include <QVideoFrame>
#include <QFileInfo>
#include <QDir>
#include <QJSValue>
#include <QtTest/QTest>
#include <stdexcept>
namespace {
struct EditorFlow {
    QQuickWindow *window=nullptr;
    QObject *timeline=nullptr,*backend=nullptr;
    QDir data{qEnvironmentVariable("CLIPPER_NATIVE_DATA_DIR")};
    const QString fixture=qEnvironmentVariable("CLIPPER_FIXTURE");
    void expect(bool ok,const QString &label) {
        if(!ok)throw std::runtime_error(label.toUtf8().constData());
        qInfo().noquote()<<"QA ok"<<label;
    }
    template<class P> bool until(P p,int ms=7000){
        QElapsedTimer clock;clock.start();
        while(!p()&&clock.elapsed()<ms)QTest::qWait(70);
        return p();
    }
    void image(const QString &name){
        QTest::qWait(320);
        if(!window->grabWindow().save(data.filePath(name+".png")))qWarning()<<"QA screenshot failed";
    }
    QVariant eval(const QString &expr) {
        QQmlExpression code(qmlContext(timeline),timeline,expr);
        auto result=code.evaluate();
        if(code.hasError())throw std::runtime_error(code.error().toString().toStdString());
        if(result.metaType().id()==qMetaTypeId<QJSValue>())return result.value<QJSValue>().toVariant();
        return result;
    }
    QQuickItem *item(const char *id){
        auto it=window->findChild<QQuickItem*>(id);
        if(!it||!it->isVisible()||!it->isEnabled())throw std::runtime_error(QByteArray("control missing or disabled: ")+id);
        return it;
    }
    void click(const char *id){
        auto it=item(id);
        QPoint p=it->mapToScene(it->boundingRect().center()).toPoint();
        if(!QRect(QPoint(),window->size()).contains(p))throw std::runtime_error(QByteArray("outside: ")+id);
        QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,p);
        QTest::qWait(230);
    }
    void key(Qt::Key k,Qt::KeyboardModifiers m=Qt::NoModifier){
        if(!window->isActive()){
            window->requestActivate();if(!QTest::qWaitForWindowActive(window,1800))qWarning()<<"QA inactive test window";
        }
        QTest::keyClick(window,k,m);QTest::qWait(140);

    }
    double duration(){return timeline->property("duration").toDouble();}
    void length(int n){expect(qAbs(duration()-n)<.001,QString("duration %1 (actual %2)").arg(n).arg(duration()));}
    QQuickItem *acceptButton(QQuickItem *item){
        if(!item||!item->isVisible()||!item->isEnabled())return nullptr;
        const QString label=item->property("text").toString().remove('&').trimmed().toLower();
        if((label=="open"||label=="save"||label=="открыть"||label=="сохранить"||label=="ok")
           &&item->width()>1&&item->height()>1)return item;
        for(auto child:item->childItems())if(auto b=acceptButton(child))return b;
        return nullptr;
    }
    void dialog(const char *button,const char *id,const QString &path) {
        auto d=window->findChild<QObject*>(id);
        expect(d!=nullptr,QString("dialog ")+id);
        auto url=QUrl::fromLocalFile(path);
        d->setProperty("currentFolder",QUrl::fromLocalFile(QFileInfo(path).absolutePath()));
        d->setProperty("selectedFile",url);
        click(button);
        expect(d->property("visible").toBool(),"file picker displayed");
        // Qt Quick picker with a deterministic file path. Accept by mouse.
        d->setProperty("selectedFile",url);
        QTest::qWait(220);
        QQuickItem *accept=nullptr;QQuickWindow *picker=window;
        for(auto top:QGuiApplication::topLevelWindows()){
            auto w=qobject_cast<QQuickWindow*>(top);
            if(w&&w->isVisible()){
                accept=acceptButton(w->contentItem());
                if(accept){picker=w;break;}
            }
        }
        if(accept){
            QTest::mouseClick(picker,Qt::LeftButton,Qt::NoModifier,accept->mapToScene(accept->boundingRect().center()).toPoint());
            QTest::qWait(320);
        }
        if(d->property("visible").toBool()){
            throw std::runtime_error("file picker did not accept mouse click");
        }else qInfo()<<"QA file picker mouse acceptance"<<id;
        QTest::qWait(350);
    }
    QVideoSink *findMonitor(QQuickItem *parent){
        if(parent->objectName()=="monitorOutput" && parent->isVisible())
            return parent->property("videoSink").value<QVideoSink*>();
        for(auto *child:parent->childItems())if(auto *s=findMonitor(child))return s;
        return nullptr;
    }
    void reportLayer(QQuickItem *obj){
        if(obj->objectName()=="monitorOutput"){
            auto *layer=obj;
            while(layer&&!layer->property("targetMs").isValid())layer=layer->parentItem();
            if(layer)for(auto key:{"targetMs","clock","running","moving","corrections","lastSeek","primed","awaitingFrame"})
                qWarning()<<key<<layer->property(key);
        }
        for(auto *child:obj->childItems())reportLayer(child);
    }
    void frameAt(double seconds){
        double actual=-1;
        const bool ok=until([&]{
            auto *sink=findMonitor(item("monitorFrame"));
            actual=sink?sink->videoFrame().startTime()/1000000.:-1;
            return actual>=0 && qAbs(actual-seconds)<.017;
        },4000);
        if(!ok){
            auto *frame=item("monitorFrame");
            qWarning()<<"cursor"<<timeline->property("cursor")<<"inspecting"<<frame->parentItem()->property("inspected");
            reportLayer(frame);
        }
        expect(ok,QString("decoded frame %1 (actual %2)").arg(seconds).arg(actual));
    }
    void checkDrags(QQuickItem *ruler,double pps){
        auto drag=[&](double x,double secs,bool cancel,const QString &label) {
            QPoint p=ruler->mapToScene(QPointF(x,48)).toPoint(),q=p+QPoint(qRound(secs*pps),0);
            QTest::mousePress(window,Qt::LeftButton,Qt::NoModifier,p);
            for (int i=1;i<=16;++i) QTest::mouseMove(window,p+(q-p)*i/16,18);
            QTest::qWait(550);
            qInfo()<<"DRAG"<<p<<q<<timeline->property("gestureHint");
            image(label);
            if(label.startsWith("11"))frameAt(28.0-1.0/30);
            if(label.startsWith("12"))frameAt(2);
            if(cancel)key(Qt::Key_Escape);
            QTest::mouseRelease(window,Qt::LeftButton,Qt::NoModifier,q);
            QTest::qWait(490);
            qInfo()<<"DRAG result"<<eval("JSON.stringify(tracks.slice(0,2).map(t=>[t.clips[0].timeline_start,t.clips[0].source_in,t.clips[0].source_out]))");
        };
        drag(30*pps-3,-2,false,"11-trim-end");length(28);
        expect(eval("tracks[1].clips[0].source_out===28").toBool(),"trim linked end");
        click("undoEdit");length(30);
        drag(3,2,false,"12-trim-start");
        expect(eval("tracks[0].clips[0].source_in===2 && tracks[1].clips[0].timeline_start===2").toBool(),"trim linked start");
        click("undoEdit");
        drag(7*pps,3,false,"13-move");length(33);
        expect(eval("tracks[1].clips[0].timeline_start===3").toBool(),"move linked audio");
        click("undoEdit");length(30);
        drag(3,3,true,"14-escape");
        expect(eval("tracks[0].clips[0].source_in===0 && tracks[1].clips[0].timeline_start===0").toBool(),"Esc aborted drag");
    }
    QQuickItem *visual(QQuickItem *parent,const QString &name){
        if(!parent->isVisible())return nullptr;
        if(parent->objectName()==name)return parent;
        for(auto *child:parent->childItems())if(auto *hit=visual(child,name))return hit;
        return nullptr;
    }
    void checkPanels(){
        expect(backend->property("exports").toList().size()==32,"isolated result list");
        window->resize(1360,820);
        window->setProperty("editorInspectorVisible",true);
        window->setProperty("editorTool",5);
        window->setProperty("inspectorMode",2);
        window->setProperty("editorMediaVisible",false);
        eval("subtitles={cues:Array.from({length:80},(_,i)=>({start:i*.35,end:i*.35+.3,text:'Реплика '+(i+1)+' про игру на стриме'}))};captionAnchor=timingSignature();forceActiveFocus()");
        QTest::qWait(550);
        auto cues=item("cueList");
        expect(cues->height()>410,"full-height captions on wide window");
        auto thumb=item("cueListScroll");
        const auto top=thumb->mapToScene(QPointF(thumb->width()/2,10)).toPoint();
        QTest::mousePress(window,Qt::LeftButton,Qt::NoModifier,top);
        for(int i=1;i<=12;++i)QTest::mouseMove(window,top+QPoint(0,int(thumb->height()*.85*i/12)),18);
        QTest::mouseRelease(window,Qt::LeftButton,Qt::NoModifier,top+QPoint(0,int(thumb->height()*.85)));
        QTest::qWait(250);
        expect(cues->property("contentY").toDouble()>1600,"draggable subtitle scrollbar");
        cues->setProperty("contentY",60*52+9);
        QTest::qWait(500);
        const double y=cues->property("contentY").toDouble();
        expect(y>3000,"scroll to end of cue list");
        auto edit=visual(window->contentItem(),"editCue61");
        expect(edit,"edit visible cue");
        QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,edit->mapToScene(edit->boundingRect().center()).toPoint());
        QTest::qWait(400);
        auto text=item("cueText");
        text->forceActiveFocus();
        key(Qt::Key_End);
        auto pos=timeline->property("cursor").toDouble();
        key(Qt::Key_Space);key(Qt::Key_Left);key(Qt::Key_Right);
        expect(timeline->property("cursor").toDouble()==pos&&text->property("text").toString().endsWith(" "),"typing does not seek or play");
        text->setProperty("text",QString("Изменённая реплика 62"));
        QMetaObject::invokeMethod(window->findChild<QObject*>("editCueDialog"),"accept");
        QTest::qWait(520);
        expect(eval("subtitles.cues[61].text==='Изменённая реплика 62'").toBool(),"cue text saved");
        expect(qAbs(cues->property("contentY").toDouble()-y)<1,"cue offset after edit");
        QTest::mouseMove(window,QPoint(190,290));QTest::qWait(450);
        image("20-cues");
        auto lower=visual(window->contentItem(),"editCue69");
        expect(lower,"lower caption in extended panel");
        QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,lower->mapToScene(lower->boundingRect().center()).toPoint());
        QTest::qWait(300);
        auto cueDialog=window->findChild<QObject*>("editCueDialog");
        expect(cueDialog->property("visible").toBool(),"lower caption accepts clicks");
        QMetaObject::invokeMethod(cueDialog,"reject");
        QTest::qWait(280);
        cues->setProperty("contentY",cues->property("contentHeight").toDouble()-cues->height());
        QTest::qWait(320);
        double bottom=cues->property("contentY").toDouble();
        eval("setCue(79,{start:27.65,end:27.95,text:'Последняя реплика'})");
        QTest::qWait(360);
        expect(qAbs(cues->property("contentY").toDouble()-bottom)<1,"last cue stays visible");
        window->resize(960,640);QTest::qWait(550);
        click("switchTheme");QTest::mouseMove(window,QPoint(190,290));QTest::qWait(450);image("26-small");
        item("captionStudio")->setProperty("section",1);image("27-speech");
        item("captionStudio")->setProperty("section",2);image("28-style");
        item("captionStudio")->setProperty("section",0);
        click("switchTheme");window->resize(1360,820);QTest::qWait(500);
        eval("forceActiveFocus()");
        key(Qt::Key_Right);
        expect(qAbs(timeline->property("cursor").toDouble()-pos-1./30)<.001,"right one frame");
        key(Qt::Key_Left);
        expect(qAbs(timeline->property("cursor").toDouble()-pos)<.001,"left one frame");
        click("scrubProject");
        key(Qt::Key_Space);QTest::qWait(540);
        expect(item("playProject")->property("text").toString().startsWith("Пауза"),"space after scrub");
        key(Qt::Key_Space);
        expect(!item("playProject")->property("text").toString().startsWith("Пауза"),"space pauses");
        key(Qt::Key_B,Qt::ControlModifier);
        expect(eval("censorRanges.length===1&&Math.abs(censorRanges[0].end-censorRanges[0].start-.4)<.001").toBool(),"400 ms mute");
        eval("censorRanges=Array.from({length:40},(_,i)=>({start:i*.6,end:i*.6+.4}));censorAnchor=timingSignature()");
        item("captionStudio")->setProperty("section",3);
        QTest::qWait(300);
        auto ranges=item("muteList");
        const auto endOffset = ranges->property("contentHeight").toDouble() - ranges->height();
        expect(endOffset > 1000, "scrollable intervals");
        ranges->setProperty("contentY",endOffset);
        QTest::qWait(250);
        eval("editCensor(33,{start:19.8,end:20.1})");
        QTest::qWait(380);
        expect(qAbs(ranges->property("contentY").toDouble()-endOffset)<1,"mute list remains at interval");
        image("21-mutes");
        eval("clearCaptions();clearCensor();focusProject()");
        window->setProperty("page",1);
        QTest::qWait(600);
        auto results=item("exportList");
        results->setProperty("contentY",20*142+13);
        QTest::qWait(350);
        double before=results->property("contentY").toDouble();
        expect(before>2700,"scroll to older shorts");
        const auto firstId = backend->property("exports").toList().at(20).toMap().value("id").toString();
        expect(until([&]{return backend->property("exportDurations").toMap().value(firstId).toDouble()==1;},8000),"MP4 card duration");
        expect(qAbs(results->property("contentY").toDouble()-before)<1,"duration leaves results in place");
        image("22-results");
        window->setProperty("page",2);
        QTest::qWait(400);
        click("saveVideo");click("startRender");
        expect(until([&]{return !timeline->property("exportJob").toString().isEmpty();},12000),"render submitted");
        expect(until([&]{return timeline->property("exportToken").toString().isEmpty();},82000),"render completed");
        expect(backend->property("exports").toList().size()==33,"new export inserted");
        window->setProperty("page",1);
        QTest::qWait(800);
        qInfo()<<"Scroll offsets"<<before<<results->property("contentY");
        expect(qAbs(results->property("contentY").toDouble()-before-142)<1,"anchor preserved after export");
        image("23-after");
        window->setProperty("page",0);
        QTest::qWait(500);
        image("24-production");
        click("clearProduction");
        auto dialog=window->findChild<QObject*>("clearDialog");
        expect(dialog&&until([&]{return !dialog->property("pending").toBool();},16000),"cleanup preview");
        qInfo()<<"Preview error"<<dialog->property("problem");
        image("25-preview");
        expect(visual(window->contentItem(),"applyCleanup"),"explicit confirmation");
        click("removeMedia");
        expect(until([&]{return !dialog->property("pending").toBool();},16000)&&!dialog->property("media").toBool(),"history-only preview");
        image("29-history");
        click("cancelCleanup");
        QTest::qWait(450);
        expect(backend->property("exports").toList().size()==33,"cancel leaves all rows");
        // Only the synthetic fixture, with an explicit marker, may be cleared.
        if (QFileInfo::exists(data.filePath("panel-fixture-only.flag"))) {
            click("clearProduction");
            expect(until([&]{return !dialog->property("pending").toBool();},16000),"reopened preview");
            auto previewPaths = dialog->property("paths");
            if(previewPaths.metaType().id()==qMetaTypeId<QJSValue>())
                previewPaths=previewPaths.value<QJSValue>().toVariant();
            const auto paths = previewPaths.toList();
            const auto base = data.canonicalPath()+"/";
            bool isolated = !data.canonicalPath().isEmpty() && paths.size()==34;
            for (const auto &path : paths){
                const auto p=QFileInfo(path.toString()).canonicalFilePath();
                if(!p.startsWith(base+"Export/")&&!p.startsWith(base+"logs/"))isolated=false;
            }
            expect(isolated,"only disposable fixture files");
            click("applyCleanup");
            expect(until([&]{return !dialog->property("pending").toBool();},20000)
                   &&dialog->property("done").toBool(),"confirmed cleanup");
            expect(until([&]{return backend->property("jobs").toList().isEmpty()
                                    &&backend->property("exports").toList().isEmpty();}),"removed all obsolete records");
            bool removed = true;
            for(const auto &p:paths)if(QFileInfo::exists(p.toString()))removed=false;
            expect(removed&&QFileInfo::exists(fixture)&&QFileInfo::exists(data.filePath("Export/keep.txt")),"preserved original and unrelated file");
            image("30-done");
            click("cancelCleanup");
            image("31-empty");
        }
        qInfo()<<"QA PANELS COMPLETE";
    }
    void audit(){
        window->resize(1360,820);
        auto page=[&](int n,const char *label){
            window->setProperty("page",n);
            QTest::mouseMove(window,QPoint(16,12));
            QTest::qWait(760);image(label);
        };
        auto inspector=[&](int tool){
            window->setProperty("editorInspectorVisible",tool>=0);
            window->setProperty("editorTool",qMax(0,tool));
            window->setProperty("inspectorMode",tool==5?2:tool==2?1:0);
            QTest::qWait(330);
        };
        eval("seek(3);forceActiveFocus()");
        QTest::qWait(1100);
        page(2,"02-editor");
        eval("markPoint(true,10);markPoint(false,15);seek(15)");
        QTest::qWait(500);image("03-range");
        eval("clearMarks();seek(3);selectOnly(tracks[0].clips[0].id)");
        inspector(0);image("04-clip");
        inspector(2);image("05-audio");
        inspector(5);
        eval("subtitles={cues:Array.from({length:15},(_,i)=>({start:i*2,end:i*2+1.9,text:['Перед нами открытый океан','Слышишь шум прибоя?','Мы вышли на рассвете','Идём вдоль берега','До горизонта ещё далеко'][i%5]}))};captionAnchor=timingSignature()");
        QTest::qWait(500);image("06-cues");
        inspector(4);
        eval("aspect='9:16';patchClip(tracks[0].clips[0].id,{framing:'crop',webcam:{enabled:true,mask_original:false,crop:{x:.08,y:.47,w:.25,h:.44},size:.68,position:'top-center'}})");
        QTest::qWait(1100);image("07-camera");
        if(qEnvironmentVariableIsSet("CLIPPER_PRO_CHECK"))checkPro();
        if(qEnvironmentVariableIsSet("CLIPPER_RENDER_CAMERA"))return;
        inspector(-1);
        eval("aspect='16:9';clearCaptions();patchClip(tracks[0].clips[0].id,{framing:'contain',webcam:null});seek(3)");
        page(0,"08-create");
        if(qEnvironmentVariableIsSet("CLIPPER_PRO_CHECK")){
            click("nextStage");image("23-format");click("nextStage");image("24-processing");
            expect(window->property("produceTab").toInt()==2,"production steps");
            auto first=visual(window->contentItem(),"stage0");
            expect(first,"return to source");
            QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,first->mapToScene(first->boundingRect().center()).toPoint());
            QTest::qWait(300);
        }
        page(1,"09-library");page(3,"10-queue");
        page(6,"11-settings");
        if(qEnvironmentVariableIsSet("CLIPPER_PRO_CHECK")){
            auto b=item("saveSettings");
            expect(b->width()>80&&b->isVisible(),"settings form available");
        }
        page(7,"12-analysis");page(8,"13-srt");
        window->setProperty("batchMode",true);page(2,"14-batch");
        window->setProperty("batchMode",false);
        page(4,"15-ai");page(5,"16-live");
        page(2,"17-project");
        click("saveVideo");image("18-export");key(Qt::Key_Escape);
        window->resize(960,640);QTest::qWait(500);click("switchTheme");
        QTest::mouseMove(window,QPoint(15,13));QTest::qWait(630);image("19-light");
        if(qEnvironmentVariableIsSet("CLIPPER_PRO_CHECK")){
            page(0,"27-small-create");page(1,"28-small-library");page(6,"29-small-settings");
            page(3,"30-small-queue");page(5,"31-small-live");page(4,"32-small-ai");
            page(7,"33-small-analysis");page(8,"34-small-srt");
            window->setProperty("batchMode",true);page(2,"35-small-batch");
        }
        qInfo()<<"QA AUDIT COMPLETE";
    }
    void checkPro(){
        auto frame=item("monitorFrame");
        auto drag=[&](const QString& name,QPoint delta){
            auto hit=visual(frame,name);
            expect(hit,"camera handle "+name);
            QPoint start=hit->mapToScene(hit->boundingRect().center()).toPoint();
            QTest::mousePress(window,Qt::LeftButton,Qt::NoModifier,start);
            for (int i=1;i<=9;++i) QTest::mouseMove(window,start+delta*i/9,30);
            QTest::qWait(220);
            if(name=="cameraCorner3")image("20-resizing");
            QTest::mouseRelease(window,Qt::LeftButton,Qt::NoModifier,start+delta);
            QTest::qWait(650);
        };
        auto cam=visual(frame,"cameraDrag");
        expect(cam,"camera picture");
        window->setProperty("editorInspectorVisible",false);
        QTest::qWait(360);
        QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,cam->mapToScene(cam->boundingRect().center()).toPoint());
        QTest::qWait(440);
        expect(window->property("editorInspectorVisible").toBool()&&window->property("editorTool").toInt()==4,"camera click opens properties");
        drag("cameraDrag",QPoint(17,92));
        expect(eval("selection.clip.webcam.free_pos.y>.15").toBool(),"free movement");
        drag("cameraCorner3",QPoint(-30,-18));
        expect(eval("selection.clip.webcam.size<.64").toBool(),"camera resize");
        image("21-moved");
        eval("undo()");
        QTest::qWait(390);
        expect(eval("selection.clip.webcam.size>.65&&selection.clip.webcam.free_pos.y>.15").toBool(),"camera resize is one undo");
        eval("redo();forceActiveFocus()");
        window->setProperty("editorTool",1);QTest::qWait(300);
        auto pan=visual(frame,"frameDrag");expect(pan,"frame surface");
        auto at=pan->mapToScene(QPointF(pan->width()*.48,pan->height()*.78)).toPoint();
        QTest::mousePress(window,Qt::LeftButton,Qt::NoModifier,at);
        QTest::mouseMove(window,at+QPoint(28,-11),100);
        QTest::mouseRelease(window,Qt::LeftButton,Qt::NoModifier,at+QPoint(28,-11));
        QTest::qWait(510);
        expect(eval("selection.clip.position_x>.05&&selection.clip.position_y<0").toBool(),"direct frame movement");
        image("26-frame");
        eval("undo()");
        window->setProperty("editorTool",4);
        QTest::qWait(370);
        key(Qt::Key_F);QTest::qWait(300);
        expect(window->property("enlarged").toBool(),"cinema");
        image("22-cinema");key(Qt::Key_F);
        QTest::qWait(420);
        expect(!window->property("enlarged").toBool(),"restore editor");
        auto rail=visual(window->contentItem(),"tool0");
        expect(rail,"vertical toolbar");
        rail->forceActiveFocus(Qt::TabFocusReason);key(Qt::Key_End);
        expect(window->activeFocusItem()->objectName()=="tool5","toolbar End");
        key(Qt::Key_Up);expect(window->activeFocusItem()->objectName()=="tool4","toolbar arrow");
        eval("forceActiveFocus()");
        if(qEnvironmentVariableIsSet("CLIPPER_RENDER_CAMERA")){
            QString project=data.filePath("camera.clipper.json");
            dialog("saveEdit","saveDialog",project);
            dialog("reopen","loadDialog",project);
            expect(eval("tracks[0].clips[0].webcam.free_pos.y>.15&&tracks[0].clips[0].webcam.size<.64").toBool(),"camera survived save and reload");
            eval("seek(3);forceActiveFocus()");QTest::qWait(720);
            image("25-saved");
            click("saveVideo");click("startRender");
            expect(until([&]{return !timeline->property("exportJob").toString().isEmpty();},12000),"camera render submitted");
            expect(until([&]{return timeline->property("exportToken").toString().isEmpty();},92000)&&!timeline->property("finishedJob").toString().isEmpty(),"camera export completed");
            qInfo()<<"QA CAMERA EXPORT COMPLETE";
        }
    }
    void tapVisual(const QString &name){
        auto it=visual(window->contentItem(),name);
        expect(it&&it->isEnabled(),name+" is available");
        QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,it->mapToScene(it->boundingRect().center()).toPoint());
        QTest::qWait(240);
    }
    void checkProduction(){
        const auto sources=backend->property("sources").toList();
        const auto vodUrl=QStringLiteral("https://www.twitch.tv/videos/9876543210");
        expect(QFileInfo::exists(data.filePath("quick-test-only.flag"))&&sources.size()==1
            &&sources.first().toMap().value("kind")=="vod"&&sources.first().toMap().value("original")==vodUrl
            &&QFileInfo(sources.first().toMap().value("local_path").toString())==QFileInfo(fixture),"isolated cached VOD");
        expect(until([&]{return window->property("profileReady").toBool();}),"saved profile loaded");
        auto input=item("productionUrl");
        expect(input->hasActiveFocus(),"Twitch field focused on launch");
        auto opts=[&](){
            QVariant value;
            QMetaObject::invokeMethod(window,"productionOptions",Q_RETURN_ARG(QVariant,value));
            return value.value<QJSValue>().isObject()?value.value<QJSValue>().toVariant().toMap():value.toMap();
        };
        auto p=opts();
        expect(p.value("short_min_seconds")==8&&p.value("short_max_seconds")==16&&p.value("short_count")==1
               &&p.value("resolution")==720&&p.value("encoder")=="cpu"&&p.value("output")=="shorts"
               &&p.value("webcam_size")==67&&p.value("analysis")=="auto"
               &&p.value("caption_design").toMap().value("position")=="top","restored format, length, style, analysis, camera and encoder");
        input->setProperty("text","invalid");
        key(Qt::Key_Return);
        expect(!item("productionError")->property("text").toString().isEmpty()&&backend->property("jobs").toList().isEmpty(),"bad URL stops before job");
        tapVisual("inputMode2");tapVisual("inputMode0");
        expect(opts()==p,"folder round trip restores Twitch settings");
        input->setProperty("text",vodUrl);input->forceActiveFocus();
        QTest::mouseMove(window,QPoint(580,14));QTest::qWait(320);image("02-link");
        click("quickFormat");QTest::qWait(480);
        auto contain=visual(window->contentItem(),"shortsContain");
        expect(contain&&contain->property("checked").toBool(),"horizontal video on blurred background");
        image("02a-contain");
        tapVisual("shortsCrop");
        expect(opts().value("short_framing")=="crop","portrait crop choice");
        image("02b-crop");
        tapVisual("shortsContain");expect(opts()==p,"return to whole frame without changing other options");
        tapVisual("stage0");QTest::qWait(320);
        expect(input->hasActiveFocus(),"focus URL after format review");
        key(Qt::Key_Return);
        expect(until([&]{return !backend->property("jobs").toList().isEmpty();},25000),"Enter creates job");
        auto results=item("productionResults");
        expect(results->mapToScene(QPointF()).x()>input->mapToScene(QPointF()).x()+input->width(),"production results to right of URL");
        image("03-running");
        auto status=[&](){auto jobs=backend->property("jobs").toList();return jobs.isEmpty()?QString():jobs.first().toMap().value("status").toString();};
        expect(until([&]{return QStringList{"failed","completed","cancelled"}.contains(status());},105000)&&status()=="completed","auto cut finished");
        expect(until([&]{return !backend->property("exports").toList().isEmpty();}),"export registered");
        expect(backend->property("jobs").toList().size()==1&&results->property("count").toInt()==1,"one job shown on right");
        expect(opts()==p&&window->property("page").toInt()==0,"no navigation or parameter reset");
        QTest::qWait(1200);image("04-result");
        window->resize(960,640);QTest::qWait(650);
        expect(results->isVisible()&&results->width()>350&&input->isVisible(),"both columns at 960");
        image("05-small");qInfo()<<"QA PRODUCTION COMPLETE";
    }
    void run(){
        if(qEnvironmentVariableIsSet("CLIPPER_SCREEN_AUDIT"))window->resize(1360,820);
        else window->resize(1200,780);
        timeline=window->findChild<QObject*>("editorTimeline");
        expect(timeline,"timeline");
        backend=qmlContext(window)->contextProperty("backend").value<QObject*>();
        expect(backend&&until([&]{return backend->property("connected").toBool();},15000),"loopback");
        expect(QFileInfo::exists(fixture)&&!QFileInfo::exists(data.filePath("case.clipper.json")),"fresh fixture");

        window->requestActivate();QTest::mouseMove(window,QPoint(590,89));if(qEnvironmentVariableIsSet("CLIPPER_SCREEN_AUDIT")||qEnvironmentVariableIsSet("CLIPPER_TEST_PRODUCTION"))QTest::qWait(1800);image("01-start");
        expect(window->property("page").toInt()==0,"start on production");
        if(qEnvironmentVariableIsSet("CLIPPER_TEST_PRODUCTION")){checkProduction();return;}
        auto editLink=visual(window->contentItem(),"page2");
        expect(editLink,"editing from production");
        QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,editLink->mapToScene(editLink->boundingRect().center()).toPoint());
        QTest::qWait(350);
        dialog("openFirst","mediaDialog",fixture);
        expect(until([&]{return duration()>0;},12000),"import");
        QTest::qWait(1800);length(30);
        expect(window->property("compositionMode").toBool(),"automatic composition");
        if(qEnvironmentVariableIsSet("CLIPPER_SCREEN_AUDIT")){audit();return;}
        if(qEnvironmentVariableIsSet("CLIPPER_PANEL_CASE")){checkPanels();return;}
        image("02-import");
        qInfo()<<"QA render"<<eval("backend.sources[0].width")<<eval("backend.sources[0].local_path");
        for(auto c:window->findChildren<QObject*>())if(c->objectName()=="monitorOutput"||c->objectName()=="monitorPlayer")qInfo()<<"QA monitor"<<c->objectName()<<c->property("width")<<c->property("height")<<c->property("source")<<c->property("position");
        auto ruler=item("timeRuler");
        double pps=timeline->property("pixelsPerSecond").toDouble();
        if(qEnvironmentVariableIsSet("CLIPPER_TEST_GESTURES"))checkDrags(ruler,pps);
        QPoint p=ruler->mapToScene(QPointF(10*pps,13)).toPoint(),q=ruler->mapToScene(QPointF(15*pps,13)).toPoint();
        QTest::mousePress(window,Qt::LeftButton,Qt::NoModifier,p);
        for(int i=1;i<=12;++i)QTest::mouseMove(window,p+(q-p)*i/12,13);
        QTest::mouseRelease(window,Qt::LeftButton,Qt::NoModifier,q);
        QTest::qWait(650);frameAt(15);image("03-select");
        qInfo()<<"QA selected"<<timeline->property("markA")<<timeline->property("markB")<<eval("rangePlan.error");
        click("applyRange");length(25);
        expect(eval("tracks[0].clips[1].source_in===15 && tracks[1].clips[1].source_in===15 && tracks[1].clips[1].timeline_start===10").toBool(),"linked edit 10..15");
        click("reviewJoin");QTest::qWait(1700);image("04-join");QTest::qWait(1820);
        frameAt(timeline->property("cursor").toDouble()+5);image("04-after");
        expect(timeline->property("cursor").toDouble()>10,"play through join");
        click("undoEdit");length(30);click("redoEdit");length(25);
        QString project=data.filePath("case.clipper.json");
        dialog("saveEdit","saveDialog",project);
        expect(QFileInfo::exists(project)&&!timeline->property("dirty").toBool(),"project saved");
        dialog("reopen","loadDialog",project);length(25);
        expect(timeline->property("message").toString().contains("открыт"),"project reopened");
        click("saveVideo");image("05-export");
        click("startRender");
        expect(until([&]{return !timeline->property("exportJob").toString().isEmpty();},12000),"export submitted");
        QTest::qWait(2500);image("06-progress");
        expect(until([&]{return timeline->property("exportToken").toString().isEmpty();},78000),"export finished");
        expect(!timeline->property("finishedJob").toString().isEmpty(),"job completed");
        length(25);image("07-ready");
        click("saveVideo");click("startRender");
        expect(until([&]{return !timeline->property("exportJob").toString().isEmpty();},12000),"second job submitted");
        click("cancelRender");
        expect(until([&]{return timeline->property("exportToken").toString().isEmpty();},18000)&&timeline->property("message").toString().contains("отмен"),"cancel");
        length(25);
        // Restore the original single clip for the second input method.
        window->requestActivate();QTest::qWait(450);
        eval("focusProject(); forceActiveFocus()");
        qInfo()<<"QA keys"<<window->isActive()<<window->activeFocusItem()<<eval("undoStack.length")<<eval("keyboardAllowed");
        for(int i=0;i<3&&duration()<29;++i)key(Qt::Key_Z,Qt::ControlModifier);
        length(30);
        key(Qt::Key_G,Qt::ControlModifier);key(Qt::Key_1);key(Qt::Key_0);key(Qt::Key_Return);
        expect(qAbs(timeline->property("cursor").toDouble()-10)<.001,"keyboard seek 10");key(Qt::Key_I);
        key(Qt::Key_G,Qt::ControlModifier);key(Qt::Key_1);key(Qt::Key_5);key(Qt::Key_Return);
        expect(qAbs(timeline->property("cursor").toDouble()-15)<.001,"keyboard seek 15");key(Qt::Key_O);
        key(Qt::Key_Delete,Qt::ShiftModifier);length(25);
        key(Qt::Key_Z,Qt::ControlModifier);length(30);key(Qt::Key_Y,Qt::ControlModifier);length(25);
        key(Qt::Key_I);key(Qt::Key_Escape);
        expect(!timeline->property("marking").toBool(),"Esc");
        window->resize(960,640);
        click("switchTheme");QTest::mouseMove(window,QPoint(210,315));frameAt(15);image("08-small");
        eval("startMedia('file:///__clipper_missing_test__.mp4')");
        expect(until([&]{return !timeline->property("readingFile").toBool();}),"opening error received");
        length(25);image("09-error");
        // One independent audio bed must keep both its original in point and position.
        eval("(function(){let ts=clone(tracks);ts.push({id:'music',name:'Music',type:'audio',clips:[{id:'bed',source_id:ts[0].clips[0].source_id,source_in:0,source_out:3,timeline_start:20,audio_enabled:true}]});tracks=ts;focusProject();markPoint(true,3);markPoint(false,5);applyRange()})()");
        expect(eval("tracks[3].clips[0].timeline_start===20 && tracks[1].clips[1].timeline_start===3 && tracks[0].clips[1].source_in===5").toBool(),"unrelated track stays put");
        eval("undo();tracks=tracks.map((t,i)=>Object.assign({},t,{locked:i===1}));focusProject();markPoint(true,3);markPoint(false,5)");
        expect(eval("!!rangePlan.error && !canGroupEdit").toBool(),"locked partner blocks edit");
        eval("clearMarks(); tracks=tracks.map(t=>Object.assign({},t,{locked:false})); focusProject();closeGap=false;markPoint(true,3);markPoint(false,5);applyRange()");
        expect(eval("tracks[0].clips[1].timeline_start===5 && tracks[1].clips[1].timeline_start===5").toBool(),"leave gap");
        length(25);
        eval("undo();closeGap=true;focusProject();markPoint(true,3);markPoint(false,5);cancelGesture()");
        expect(eval("!marking").toBool(),"cancel mark");
        eval("startMedia("+QString("'")+QUrl::fromLocalFile(fixture).toString()+"')");
        expect(until([&]{return !timeline->property("readingFile").toBool();},15000),"second import complete");
        expect(eval("!!waitingSource && duration===25").toBool(),"second file in library only");
        eval("waitingSource=null; focusProject(); addCensor();");
        expect(eval("censorRanges.length===1").toBool(),"mute command");
        eval("undo()");
        expect(eval("censorRanges.length===0").toBool(),"undo mute");
        // Timed layers on a single programme must follow continuous edits.
        eval("tracks=tracks.filter(t=>t.id!=='music');focusProject();subtitles={cues:[{start:7,end:8,text:'test'}]};textOverlays=[{id:'one',start:1,end:8,text:'title'}];censorRanges=[{start:6,end:6.25}];captionAnchor=timingSignature();censorAnchor=timingSignature();markPoint(true,3);markPoint(false,5);applyRange()");
        expect(eval("subtitles.cues[0].start===5 && textOverlays[0].end===6 && censorRanges[0].start===4 && !sidecarsStale").toBool(),"ripple captions, title and mute");
        eval("undo()");
        expect(eval("subtitles.cues[0].start===7 && censorRanges[0].start===6").toBool(),"one undo restores timed layers");
        eval("clearCaptions();clearCensor();textOverlays=[];focusProject();contextOpen=false;selectOnly('')");
        auto surface=item("monitorFrame");
        QTest::mouseClick(window,Qt::LeftButton,Qt::NoModifier,surface->mapToScene(surface->boundingRect().center()).toPoint());
        QTest::qWait(280);
        expect(eval("!!selection && contextOpen").toBool(),"click on picture selects the video");
        eval("focusProject();closeGap=true;markPoint(true,3);markPoint(false,5)");
        frameAt(5);image("10-range-small");
        qInfo()<<"QA COMPLETE";
    }
};
void runEditorTest(){
    if(!qEnvironmentVariableIsSet("CLIPPER_FIXTURE")||!qEnvironmentVariableIsSet("CLIPPER_NATIVE_DATA_DIR"))return;
    QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs);
    QTimer::singleShot(900,qApp,[]{
        EditorFlow test;
        for(auto w:QGuiApplication::topLevelWindows())if(auto q=qobject_cast<QQuickWindow*>(w);q&&q->isVisible()&&q->title().startsWith("Clipper"))test.window=q;
        if(!test.window){QCoreApplication::exit(19);return;}
        try{test.run();QCoreApplication::exit(0);}
        catch(const std::exception &err){
            qWarning()<<"QA FAIL"<<err.what();
            if(test.timeline)qWarning()<<test.timeline->property("message");
            if(test.backend)qWarning()<<test.backend->property("notice");
            test.image("failure");QCoreApplication::exit(18);
        }
    });
}
Q_COREAPP_STARTUP_FUNCTION(runEditorTest)
}
