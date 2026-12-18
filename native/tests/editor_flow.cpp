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
    void run(){
        window->resize(1200,780);
        timeline=window->findChild<QObject*>("editorTimeline");
        expect(timeline,"timeline");
        backend=qmlContext(window)->contextProperty("backend").value<QObject*>();
        expect(backend&&until([&]{return backend->property("connected").toBool();},15000),"loopback");
        expect(QFileInfo::exists(fixture)&&!QFileInfo::exists(data.filePath("case.clipper.json")),"fresh fixture");

        window->requestActivate();QTest::mouseMove(window,QPoint(50,350));image("01-start");
        dialog("openFirst","mediaDialog",fixture);
        expect(until([&]{return duration()>0;},12000),"import");
        QTest::qWait(1800);length(30);
        expect(window->property("compositionMode").toBool(),"automatic composition");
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
