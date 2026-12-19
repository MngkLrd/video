#include <QGuiApplication>
#include <QClipboard>
#include <QIcon>
#include <QFontDatabase>
#include <QFontMetrics>
#include <QQuickWindow>
#include <QImage>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>
#include <QNetworkAccessManager>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QTimer>
#include <QDesktopServices>
#include <QUrl>
#include <QRegularExpression>
#include <QVariantMap>
#include <QCommandLineParser>
#include <functional>
#include <QFile>
#include <QFileInfo>
#include <QSaveFile>
#include <QMutex>
#include <QMutexLocker>
#include <QLoggingCategory>
#include <QDir>
#include <QStandardPaths>
#include <QUuid>
#include <QDataStream>
#include <QTemporaryDir>
#include <QAudioSource>
#include <QAudioDevice>
#include <QMediaDevices>
#include <QAudioOutput>
#include <QMediaPlayer>
#include <QVideoSink>
#include <QVideoFrame>
#include <QAudioBufferOutput>
#include <QAudioBuffer>
#include <QElapsedTimer>
#include <QtQml/qqml.h>
#include <cmath>
#include <algorithm>
#include <cstdlib>

static void smokeLog(QtMsgType type, const QMessageLogContext &, const QString &msg) {
    static QMutex mutex; QMutexLocker lock(&mutex);
    QFile f(qEnvironmentVariable("CLIPPER_QT_LOG"));
    if (f.open(QIODevice::WriteOnly | QIODevice::Append)) { f.write(msg.toUtf8()); f.write("\n"); }
    if (type == QtFatalMsg) std::abort();
}


class NativeAudioVoice : public QObject {
    Q_OBJECT
    Q_PROPERTY(double left READ left NOTIFY levelsChanged)
    Q_PROPERTY(double right READ right NOTIFY levelsChanged)
public:
    explicit NativeAudioVoice(QObject *parent=nullptr): QObject(parent) {
        player_.setAudioOutput(&output_);player_.setAudioBufferOutput(&buffer_);
        connect(&player_,&QMediaPlayer::seekableChanged,this,[this](bool ready){if(ready)apply(true);});
        connect(&player_,&QMediaPlayer::tracksChanged,this,[this]{if(player_.activeVideoTrack()!=-1)player_.setActiveVideoTrack(-1);});
        connect(&buffer_,&QAudioBufferOutput::audioBufferReceived,this,[this](const QAudioBuffer &b){
            if(!playing_||!b.isValid()||(meter_.isValid()&&meter_.elapsed()<90))return;
            meter_.start();const auto f=b.format();const int ch=f.channelCount();if(ch<1)return;
            auto sample=[&](int i)->double{
                switch(f.sampleFormat()){
                    case QAudioFormat::UInt8:return (double(b.constData<quint8>()[i])-128.)/128.;
                    case QAudioFormat::Int16:return double(b.constData<qint16>()[i])/32768.;
                    case QAudioFormat::Int32:return double(b.constData<qint32>()[i])/2147483648.;
                    case QAudioFormat::Float:return double(b.constData<float>()[i]);
                    default:return 0.;
                }
            };
            double l=0,r=0;for(int i=0;i+ch<=b.sampleCount();i+=ch){l=std::max(l,std::abs(sample(i)));r=std::max(r,std::abs(sample(i+(ch>1?1:0))));}
            left_=std::min(1.,l*gain_);right_=std::min(1.,r*gain_);emit levelsChanged();
        });
    }
    double left()const{return left_;}double right()const{return right_;}
    Q_INVOKABLE void sync(const QUrl &url,double position,bool playing,double gain){
        target_=qint64(std::max(0.,position));playing_=playing;gain_=std::clamp(gain,0.,1.);output_.setVolume(float(gain_));
        if(player_.source()!=url){player_.stop();player_.setSource(url);}
        if(!playing_&&(left_!=0||right_!=0)){left_=right_=0;emit levelsChanged();}apply(false);
    }
signals:
    void levelsChanged();
private:
    void apply(bool force){
        if(player_.source().isEmpty())return;
        if(!playing_){if(player_.playbackState()==QMediaPlayer::PlayingState)player_.pause();return;}
        if(!player_.isSeekable())return;
        if(force||std::abs(player_.position()-target_)>220||player_.playbackState()!=QMediaPlayer::PlayingState)player_.setPosition(target_);
        if(player_.playbackState()!=QMediaPlayer::PlayingState)player_.play();
    }
    QAudioOutput output_; QAudioBufferOutput buffer_; QMediaPlayer player_;
    QElapsedTimer meter_;qint64 target_=0;bool playing_=false;double gain_=1,left_=0,right_=0;
};

class Backend final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList sources READ sources NOTIFY stateChanged)
    Q_PROPERTY(QVariantList jobs READ jobs NOTIFY stateChanged)
    Q_PROPERTY(QVariantList exports READ exports NOTIFY exportsChanged)
    Q_PROPERTY(QVariantList savedIds READ savedIds NOTIFY savedIdsChanged)
    Q_PROPERTY(QVariantMap exportDurations READ exportDurations NOTIFY exportDurationsChanged)
    Q_PROPERTY(QVariantMap components READ components NOTIFY componentsChanged)
    Q_PROPERTY(QVariantMap dependencies READ dependencies NOTIFY componentsChanged)
    Q_PROPERTY(QVariantMap browserStatus READ browserStatus NOTIFY componentsChanged)
    Q_PROPERTY(QVariantList moments READ moments NOTIFY momentsChanged)
    Q_PROPERTY(QVariantList exportPresets READ exportPresets NOTIFY exportPresetsChanged)
    Q_PROPERTY(QVariantMap waveforms READ waveforms NOTIFY waveformsChanged)
    Q_INVOKABLE void loadExportSubtitles(const QString&id,const QString&token){
        if(!connected_||!validId(id)){emit exportSubtitlesLoaded(token,{},"Результат недоступен.");return;}
        request("/api/exports/"+id+"/subtitles",{},false,[this,token](const QJsonObject&o,const QString&e){emit exportSubtitlesLoaded(token,o.toVariantMap(),e);});
    }
    Q_INVOKABLE void saveExportSubtitles(const QString&id,const QVariantMap&payload,const QString&token){
        if(!connected_||!validId(id)){emit exportSubtitlesSaved(token,"Результат недоступен.");return;}
        request("/api/exports/"+id+"/subtitles",QJsonObject::fromVariantMap(payload),true,[this,token](const QJsonObject&,const QString&e){emit exportSubtitlesSaved(token,e);});
    }
    Q_INVOKABLE void renderExportSubtitles(const QString&id,const QVariantMap&options){if(validId(id)){auto payload=QJsonObject::fromVariantMap(options);payload.insert("export_id",id);mutate("/api/jobs/subtitle-render",payload);}}
    Q_INVOKABLE QUrl exportCleanUrl(const QString&id)const{return validId(id)&&!base_.isEmpty()?base_.resolved(QUrl("/api/exports/"+id+"/clean-video")):QUrl();}
    Q_PROPERTY(QVariantList reviewItems READ reviewItems NOTIFY reviewChanged)
    Q_PROPERTY(QVariantMap directorPlan READ directorPlan NOTIFY reviewChanged)
    Q_PROPERTY(QVariantList captionFonts READ captionFonts NOTIFY captionCatalogChanged)
    Q_PROPERTY(QVariantList captionPresets READ captionPresets NOTIFY captionCatalogChanged)
    Q_PROPERTY(QVariantMap settings READ settings NOTIFY settingsChanged)
    Q_PROPERTY(QVariantMap productionPreferences READ productionPreferences NOTIFY productionPreferencesChanged)
    Q_PROPERTY(QVariantList liveSessions READ liveSessions NOTIFY liveChanged)
    Q_PROPERTY(QVariantMap liveDetail READ liveDetail NOTIFY liveChanged)
    Q_PROPERTY(QVariantMap liveCapabilities READ liveCapabilities NOTIFY liveChanged)
    Q_PROPERTY(QVariantMap liveBrowser READ liveBrowser NOTIFY liveChanged)
    Q_PROPERTY(QString liveSelected READ liveSelected NOTIFY liveChanged)
    Q_PROPERTY(QString liveNotice READ liveNotice NOTIFY liveChanged)
    Q_PROPERTY(bool liveBusy READ liveBusy NOTIFY liveChanged)
    Q_PROPERTY(bool recording READ recording NOTIFY recordingChanged)
    Q_PROPERTY(int recordingSeconds READ recordingSeconds NOTIFY recordingChanged)
    Q_PROPERTY(bool dspBusy READ dspBusy NOTIFY dspChanged)
    Q_PROPERTY(bool dspPlaying READ dspPlaying NOTIFY dspChanged)
    Q_PROPERTY(bool connected READ connected NOTIFY stateChanged)
    Q_PROPERTY(QVariantMap uiPreferences READ uiPreferences NOTIFY uiPreferencesChanged)
    Q_PROPERTY(bool lightTheme READ lightTheme NOTIFY uiPreferencesChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString notice READ notice NOTIFY noticeChanged)
public:
    explicit Backend(QUrl base, QObject *parent = nullptr) : QObject(parent), base_(base), net_(this) {
        loadUiPreferences();
        net_.setProxy(QNetworkProxy(QNetworkProxy::NoProxy));
        dspPlayer_.setAudioOutput(&dspOutput_);
        connect(&dspPlayer_,&QMediaPlayer::playbackStateChanged,this,[this]{emit dspChanged();});
        connect(&dspPlayer_,&QMediaPlayer::errorOccurred,this,[this](QMediaPlayer::Error,const QString&e){setNotice(e);emit dspChanged();});
        recTimer_.setInterval(250);connect(&recTimer_,&QTimer::timeout,this,[this]{emit recordingChanged();if(recordingSeconds()>=1800)stopRecording(false);});
        poll_.setInterval(2500);
        livePoll_.setInterval(2500);connect(&livePoll_,&QTimer::timeout,this,[this]{if(connected_)refreshLive();});
        componentPoll_.setInterval(8000);
        connect(&componentPoll_, &QTimer::timeout, this, &Backend::refreshComponents);
        connect(&poll_, &QTimer::timeout, this, &Backend::refresh);
        if (base_.isValid() && !base_.isEmpty()) { poll_.start(); componentPoll_.start();livePoll_.start(); QTimer::singleShot(0, this, &Backend::refresh); QTimer::singleShot(0, this, &Backend::refreshAi); }
    }
    ~Backend() override {if(recorder_)finishRecording(false,false);}
    QVariantList captionFonts()const{return captionFonts_;}
    QVariantList captionPresets()const{return captionPresets_;}
    Q_INVOKABLE QUrl captionFontUrl(const QString &id)const{
        if(id=="legacy"||!QRegularExpression("^(open-sans-heavy|noto-sans|noto-serif|custom-[0-9a-f]{24})$").match(id).hasMatch())return {};
        return base_.isEmpty()?QUrl():base_.resolved(QUrl("/api/caption-studio/fonts/"+id));
    }
    Q_INVOKABLE void refreshCaptionCatalog(){
        if(base_.isEmpty()||captionCatalogBusy_)return;
        captionCatalogBusy_=true;request("/api/caption-studio",{},false,[this](const QJsonObject&o,const QString&e){
            captionCatalogBusy_=false;if(!e.isEmpty()){setNotice(e);return;}captionFonts_=o.value("fonts").toArray().toVariantList();captionPresets_=o.value("presets").toArray().toVariantList();emit captionCatalogChanged();
        });
    }
    Q_INVOKABLE void saveCaptionPreset(const QString &name,const QVariantMap &design){
        if(!connected_||name.trimmed().isEmpty())return;
        request("/api/caption-studio/presets",{{"name",name.trimmed()},{"design",QJsonObject::fromVariantMap(design)}},true,[this](const QJsonObject&,const QString&e){
            setNotice(e.isEmpty()?"Пресет сохранён.":e);if(e.isEmpty())refreshCaptionCatalog();
        });
    }
    Q_INVOKABLE void importCaptionFont(const QUrl &url){
        if(!url.isLocalFile()||!connected_)return;
        QFile file(url.toLocalFile());if(!file.open(QIODevice::ReadOnly)||file.size()<12||file.size()>8*1024*1024){setNotice("Выберите TTF/OTF до 8 МБ.");return;}
        QNetworkRequest req(base_.resolved(QUrl("/api/caption-studio/fonts")));req.setHeader(QNetworkRequest::ContentTypeHeader,"application/octet-stream");req.setTransferTimeout(30000);
        req.setAttribute(QNetworkRequest::RedirectPolicyAttribute,QNetworkRequest::ManualRedirectPolicy);
        auto *reply=net_.post(req,file.readAll());connect(reply,&QNetworkReply::finished,this,[this,reply]{
            const auto o=QJsonDocument::fromJson(reply->readAll()).object();const QString err=reply->errorString();const bool failed=reply->error()!=QNetworkReply::NoError;reply->deleteLater();
            if(failed||!o.value("ok").toBool()){setNotice(o.value("error").toString(err));return;}
            captionFonts_=o.value("fonts").toArray().toVariantList();captionPresets_=o.value("presets").toArray().toVariantList();emit captionCatalogChanged();emit captionFontImported(o.value("id").toString());setNotice("Шрифт добавлен.");
        });
    }
    QVariantMap settings()const{return settings_;}
    QVariantMap productionPreferences()const{return productionPreferences_;}
    QVariantList liveSessions()const{return liveSessions_;}
    QVariantMap liveDetail()const{return liveDetail_;}
    QVariantMap liveCapabilities()const{return liveCapabilities_;}
    Q_INVOKABLE void refreshLiveCapabilities(){if(!connected_)return;request("/api/live-scout/capabilities",{},false,[this](const QJsonObject&o,const QString&e){if(e.isEmpty()){liveCapabilities_=o.toVariantMap();emit liveChanged();}});}
    Q_INVOKABLE void previewLiveRecovery(const QVariantMap&params,const QString&token){
        if(!connected_||!validId(liveSelected_)){emit liveRecoveryPreview(token,{},"Сессия недоступна.");return;}
        auto p=QJsonObject::fromVariantMap(params);p.insert("session_id",liveSelected_);
        request("/api/live-scout/preview-recovery",p,true,[this,token](const QJsonObject&o,const QString&e){emit liveRecoveryPreview(token,o.toVariantMap(),e);});
    }
    QVariantMap liveBrowser()const{return liveBrowser_;}
    QString liveSelected()const{return liveSelected_;}
    QString liveNotice()const{return liveNotice_;}
    bool liveBusy()const{return liveBusy_||livePolling_;}
    Q_INVOKABLE void refreshSettings(){
        if(base_.isEmpty()||settingsBusy_)return;
        settingsBusy_=true;request("/api/state",{},false,[this](const QJsonObject&o,const QString&e){
            settingsBusy_=false;if(!e.isEmpty()){setNotice(e);emit preferencesUnavailable(e);return;}
            settings_=o.value("settings").toObject().toVariantMap();emit settingsChanged();
        });
    }
    Q_INVOKABLE void saveSettings(const QVariantMap &data,bool portable=false){
        if(!connected_||settingsBusy_)return;
        settingsBusy_=true;request(portable?"/api/settings/portable-export":"/api/settings",QJsonObject::fromVariantMap(data),true,[this](const QJsonObject&o,const QString&e){
            settingsBusy_=false;if(!e.isEmpty()){setNotice(e);return;}
            settings_=o.value("settings").toObject().toVariantMap();emit settingsChanged();setNotice("Настройки сохранены.");
        });
    }
    Q_INVOKABLE void openFolder(const QString &kind,const QString &jobId){
        if(!connected_||!QStringList{"exports","timeline_export","job","downloads","imports","data"}.contains(kind))return;
        request("/api/open-dir",{{"kind",kind},{"job_id",jobId}},true,[this](const QJsonObject&,const QString&e){if(!e.isEmpty())setNotice(e);});
    }
    Q_INVOKABLE void loadProductionPreferences(){
        if(base_.isEmpty()||prefsLoading_)return;
        prefsLoading_=true;request("/api/production/preferences",{},false,[this](const QJsonObject&o,const QString&e){
            prefsLoading_=false;if(!e.isEmpty()){setNotice(e);emit preferencesUnavailable(e);return;}
            productionPreferences_=o.value("preferences").toObject().toVariantMap();emit productionPreferencesChanged();
        });
    }
    Q_INVOKABLE void saveProductionPreferences(const QVariantMap &values){
        if(!connected_)return;
        auto p=QJsonObject::fromVariantMap(values);
        for(const auto &key:QStringList{"url","source_id","folder_path","range_start_seconds","range_end_seconds","webcam_crop","refresh_analysis"})p.remove(key);
        request("/api/production/preferences",{{"preferences",p}},true,[this,p](const QJsonObject&,const QString&e){
            if(!e.isEmpty()){setNotice(e);return;}productionPreferences_=p.toVariantMap();setNotice("Параметры нарезки сохранены.");
        });
    }
    Q_INVOKABLE void requestProductionPlan(const QString &id){
        if(!validId(id))return;
        request("/api/production/jobs/"+id+"/selection",{},false,[this,id](const QJsonObject&o,const QString&e){emit productionPlanReady(id,o.value("selection").toObject().toVariantMap(),e);});
    }
    Q_INVOKABLE void refreshLive(){
        if(base_.isEmpty()||livePolling_||liveBusy_)return;
        livePolling_=true;emit liveChanged();
        request("/api/live-scout/sessions",{},false,[this](const QJsonObject&o,const QString&e){
            if(!e.isEmpty()){livePolling_=false;liveNotice_=e;emit liveChanged();return;}
            liveSessions_=o.value("sessions").toArray().toVariantList();
            bool capturing=false;for(const auto &v:liveSessions_)if(v.toMap().value("status").toString()=="capturing")capturing=true;livePoll_.setInterval(capturing?2500:8000);
            bool found=false;for(const auto &v:liveSessions_)if(v.toMap().value("id").toString()==liveSelected_)found=true;
            if(!found){liveSelected_.clear();for(const auto&v:liveSessions_)if(v.toMap().value("status").toString()=="capturing"){liveSelected_=v.toMap().value("id").toString();break;}
                if(liveSelected_.isEmpty()&&!liveSessions_.isEmpty())liveSelected_=liveSessions_.first().toMap().value("id").toString();}
            request("/api/live-scout/browser/status",{},false,[this](const QJsonObject&b,const QString&err){
                if(err.isEmpty())liveBrowser_=b.toVariantMap();
                const auto id=liveSelected_;
                if(!validId(id)){liveDetail_.clear();livePolling_=false;emit liveChanged();return;}
                request("/api/live-scout/"+id,{},false,[this,id](const QJsonObject&d,const QString&error){
                    livePolling_=false;if(id==liveSelected_){if(error.isEmpty())liveDetail_=d.toVariantMap();else liveNotice_=error;}
                    emit liveChanged();
                });
            });
        });
    }
    Q_INVOKABLE void selectLive(const QString &id){
        if(!validId(id)||liveBusy_||livePolling_)return;
        liveSelected_=id;liveDetail_.clear();emit liveChanged();refreshLive();
    }
    Q_INVOKABLE void startLive(const QString &channel,const QString &profile){
        if(!connected_||liveBusy_||livePolling_)return;
        liveBusy_=true;liveNotice_="Проверка активной сессии…";emit liveChanged();
        request("/api/live-scout/sessions",{},false,[this,channel,profile](const QJsonObject&o,const QString&e){
            if(!e.isEmpty()){finishLive(e);return;}
            for(const auto &v:o.value("sessions").toArray()){
                const auto s=v.toObject();if(s.value("status").toString()=="capturing"){liveSelected_=s.value("id").toString();finishLive("Сначала остановите активную сессию.");return;}
            }
            request("/api/live-scout/start",{{"channel",channel},{"profile",profile},{"capture_surface","browser"}},true,[this,channel](const QJsonObject&s,const QString&error){
                if(!error.isEmpty()){finishLive(error);return;}
                const auto id=s.value("session").toObject().value("id").toString();liveSelected_=id;
                if(!validId(id)){finishLive("Некорректный ID сессии.");return;}
                liveNotice_="Запуск отдельного Chromium…";emit liveChanged();
                request("/api/live-scout/browser/launch",{{"channel",channel}},true,[this,id](const QJsonObject&b,const QString&err){
                    if(!err.isEmpty()){request("/api/live-scout/stop",{{"session_id",id}},true,[this,err](const QJsonObject&,const QString&stopError){finishLive(err+(stopError.isEmpty()?QString():QString(" / ")+stopError));});return;}
                    liveBrowser_=b.toVariantMap();
                    request("/api/live-scout/browser/control-panel",{},true,[this](const QJsonObject&,const QString&panelError){
                        finishLive(panelError.isEmpty()?"Chromium открыт. Выберите Twitch-вкладку в панели захвата.":"Chromium открыт. Откройте панель захвата вручную: "+panelError);
                    });
                });
            });
        });
    }
    Q_INVOKABLE void liveAction(const QString &action,const QVariantMap &params){
        static const QStringList allowed{"browser/control-panel","stop","marker","vod","align","fingerprint-align","recover"};
        if(!connected_||liveBusy_||livePolling_||!allowed.contains(action))return;
        if(action!="browser/control-panel"&&!validId(liveSelected_))return;
        auto p=QJsonObject::fromVariantMap(params);if(action!="browser/control-panel")p.insert("session_id",liveSelected_);
        liveBusy_=true;liveNotice_="Выполняется запрос…";emit liveChanged();
        request("/api/live-scout/"+action,p,true,[this,action](const QJsonObject&o,const QString&e){
            if(!e.isEmpty()){finishLive(e);return;}
            QString msg="Готово.";
            if(action=="align"){const auto s=o.value("summary").toObject();msg=QString("Сопоставлено: %1 диапазонов, %2 мин.").arg(s.value("count").toInt()).arg(s.value("duration_seconds").toDouble()/60.,0,'f',1);}
            if(action=="recover"||action=="fingerprint-align")msg="Задача поставлена в очередь: "+o.value("id").toString();
            if(action=="stop")msg="Сессия остановлена. Архив VOD можно привязать.";
            if(action=="marker")msg="Момент отмечен.";
            finishLive(msg);refresh();
        });
    }
    Q_INVOKABLE QString readNativeDraft(){
        const auto path=nativeDraftPath();if(path.isEmpty())return {};
        QFile f(path);if(!f.open(QIODevice::ReadOnly)||f.size()>5000000)return {};
        auto bytes=f.readAll();return QJsonDocument::fromJson(bytes).isObject()?QString::fromUtf8(bytes):QString();
    }
    Q_INVOKABLE bool writeNativeDraft(const QString &json){
        if(json.size()>5000000||!QJsonDocument::fromJson(json.toUtf8()).isObject())return false;
        const auto path=nativeDraftPath();if(path.isEmpty())return false;
        QSaveFile f(path);const auto bytes=json.toUtf8();return f.open(QIODevice::WriteOnly)&&f.write(bytes)==bytes.size()&&f.commit();
    }
    Q_INVOKABLE QVariantList importSrt(const QUrl &url,double duration){
        QVariantList rows;if(!url.isLocalFile())return rows;
        QFile f(url.toLocalFile());if(!f.open(QIODevice::ReadOnly)||f.size()>8000000){setNotice("SRT недоступен или слишком большой.");return rows;}
        QString text=QString::fromUtf8(f.readAll());if(text.startsWith(QChar(0xfeff)))text.remove(0,1);
        text.replace("\r\n","\n");text.replace('\r','\n');
        const QRegularExpression clock(R"(^(\d{1,3}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{1,3}):(\d{2}):(\d{2})[,.](\d{3})(?:\s.*)?$)");
        auto time=[](const QRegularExpressionMatch&m,int i){return m.captured(i).toInt()*3600.+m.captured(i+1).toInt()*60.+m.captured(i+2).toInt()+m.captured(i+3).toInt()/1000.;};
        for(const auto &block:text.split(QRegularExpression("\\n\\s*\\n"),Qt::SkipEmptyParts)){
            auto lines=block.trimmed().split('\n');if(lines.isEmpty())continue;
            int n=lines[0].trimmed().contains("-->")?0:1;
            if(lines.size()<=n+1){setNotice("Неверная структура SRT.");return {};}
            const auto m=clock.match(lines[n].trimmed());if(!m.hasMatch()){setNotice("Неверный таймкод SRT.");return {};}
            double a=time(m,1),b=time(m,5);const auto caption=lines.mid(n+1).join("\n").trimmed();
            if(m.captured(2).toInt()>59||m.captured(3).toInt()>59||m.captured(6).toInt()>59||m.captured(7).toInt()>59||a<0||b<=a||b-a>120||b>duration+.001||caption.isEmpty()||caption.size()>500||rows.size()>=10000){setNotice("SRT выходит за границы проекта или лимиты.");return {};}
            rows.append(QVariantMap{{"start",a},{"end",b},{"text",caption}});
        }
        std::sort(rows.begin(),rows.end(),[](const QVariant&a,const QVariant&b){return a.toMap().value("start").toDouble()<b.toMap().value("start").toDouble();});
        if(rows.isEmpty())setNotice("SRT не содержит субтитров.");return rows;
    }
    Q_INVOKABLE bool exportSrt(const QUrl &url,const QVariantList &rows){
        if(!url.isLocalFile()||rows.isEmpty()||rows.size()>10000)return false;
        auto stamp=[](double t){const qint64 ms=qRound64(t*1000);return QString("%1:%2:%3,%4").arg(ms/3600000,2,10,QChar('0')).arg(ms/60000%60,2,10,QChar('0')).arg(ms/1000%60,2,10,QChar('0')).arg(ms%1000,3,10,QChar('0'));};
        QString out;int i=0;
        for(const auto&v:rows){const auto r=v.toMap();double a=r.value("start").toDouble(),b=r.value("end").toDouble();const auto text=r.value("text").toString().trimmed();
            if(!std::isfinite(a)||!std::isfinite(b)||a<0||b<=a||b>14401||text.isEmpty()||text.size()>500)return false;
            out+=QString::number(++i)+"\n"+stamp(a)+" --> "+stamp(b)+"\n"+text+"\n\n";}
        QSaveFile f(url.toLocalFile());const auto bytes=out.toUtf8();
        const bool ok=f.open(QIODevice::WriteOnly)&&f.write(bytes)==bytes.size()&&f.commit();setNotice(ok?"SRT сохранён.":"Не удалось сохранить SRT.");return ok;
    }
    bool recording()const{return recorder_!=nullptr;}
    int recordingSeconds()const{return recorder_&&recordClock_.isValid()?int(recordClock_.elapsed()/1000):0;}
    bool dspBusy()const{return dspBusy_;}
    bool dspPlaying()const{return dspPlayer_.playbackState()==QMediaPlayer::PlayingState;}
    Q_INVOKABLE void startRecording(){
        if(recording()||busy_||!connected_)return;stopDsp();
        const auto device=QMediaDevices::defaultAudioInput();if(device.isNull()){setNotice("Микрофон не найден.");return;}
        QAudioFormat fmt;fmt.setSampleRate(48000);fmt.setChannelCount(1);fmt.setSampleFormat(QAudioFormat::Int16);
        if(!device.isFormatSupported(fmt))fmt=device.preferredFormat();
        if(!fmt.isValid()||fmt.bytesPerFrame()<=0||fmt.sampleFormat()==QAudioFormat::Unknown){setNotice("Формат микрофона не поддерживается.");return;}
        const QString dir=QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)+"/Recordings";
        if(!QDir().mkpath(dir)){setNotice("Не удалось создать папку записи.");return;}
        recordPath_=dir+"/Voice-"+QUuid::createUuid().toString(QUuid::WithoutBraces)+".wav";
        recordFile_.setFileName(recordPath_);
        if(!recordFile_.open(QIODevice::ReadWrite)||recordFile_.write(QByteArray(44,char(0)))!=44){recordFile_.close();setNotice("Не удалось открыть WAV.");return;}
        recordFormat_=fmt;recorder_=new QAudioSource(device,fmt,this);
        connect(recorder_,&QAudioSource::stateChanged,this,[this](QtAudio::State state){
            if(recorder_&&state==QtAudio::StoppedState&&recorder_->error()!=QtAudio::NoError)
                QTimer::singleShot(0,this,[this]{if(recorder_){finishRecording(false,true);setNotice("Микрофон остановлен с ошибкой. Проверьте разрешения Windows.");}});
        });
        recordClock_.start();recTimer_.start();emit recordingChanged();recorder_->start(&recordFile_);setNotice("Идёт запись микрофона.");
    }
    Q_INVOKABLE void stopRecording(bool discard=false){finishRecording(discard,true);}
    Q_INVOKABLE void stopDsp(){++dspGeneration_;dspBusy_=false;dspPlayer_.stop();dspPlayer_.setSource(QUrl());emit dspChanged();}
    Q_INVOKABLE void previewDsp(const QVariantMap &options){
        if(!connected_||recording())return;stopDsp();const auto gen=dspGeneration_;dspBusy_=true;emit dspChanged();
        QNetworkRequest req(base_.resolved(QUrl("/api/editor/audio-preview")));req.setHeader(QNetworkRequest::ContentTypeHeader,"application/json");req.setTransferTimeout(60000);
        req.setAttribute(QNetworkRequest::RedirectPolicyAttribute,QNetworkRequest::ManualRedirectPolicy);
        auto *reply=net_.post(req,QJsonDocument(QJsonObject::fromVariantMap(options)).toJson(QJsonDocument::Compact));
        connect(reply,&QNetworkReply::finished,this,[this,reply,gen]{
            const QByteArray data=reply->readAll();const QString err=reply->errorString();const bool failed=reply->error()!=QNetworkReply::NoError;reply->deleteLater();
            if(gen!=dspGeneration_)return;dspBusy_=false;emit dspChanged();
            if(failed||data.size()<44||data.size()>16*1024*1024||!data.startsWith("RIFF")){setNotice(QJsonDocument::fromJson(data).object().value("error").toString(err));return;}
            if(!dspDir_.isValid()){setNotice("Не удалось создать временную папку.");return;}
            const QString path=dspDir_.filePath(QUuid::createUuid().toString(QUuid::WithoutBraces)+".wav");QFile f(path);
            if(!f.open(QIODevice::WriteOnly)||f.write(data)!=data.size()){setNotice("Не удалось сохранить предпросмотр.");return;}
            f.close();dspPlayer_.setSource(QUrl::fromLocalFile(path));dspPlayer_.play();setNotice("Точный DSP-предпросмотр выбранного отрезка.");
        });
    }
    Q_INVOKABLE void loadEditData(const QString &sourceId,const QString &token){
        if(!connected_||!QRegularExpression("^[a-f0-9]{12}$").match(sourceId).hasMatch()){emit sourceEditData(token,sourceId,{},"Источник недоступен.");return;}
        request("/api/sources/"+sourceId+"/edit-data",{},false,[this,token,sourceId](const QJsonObject&o,const QString&e){emit sourceEditData(token,sourceId,o.toVariantMap(),e);});
    }
    Q_INVOKABLE void requestSpeech(const QVariantMap &project,const QString &sourceId,const QString &model,const QString &action,const QString &language,const QString &token){
        if(!connected_){emit speechFailed(token,"Движок не подключён.");return;}
        request("/api/jobs/timeline-subtitles",{{"project",QJsonObject::fromVariantMap(project)},{"source_id",sourceId},{"whisper_model",model},{"speech_action",action},{"language",language}},true,
            [this,token](const QJsonObject&o,const QString&e){if(!e.isEmpty())emit speechFailed(token,e);else{emit speechQueued(token,o.value("id").toString());refresh();}});
    }
    Q_INVOKABLE void speechResult(const QString &id,const QString &token){
        if(!QRegularExpression("^[a-f0-9]{12}$").match(id).hasMatch())return;
        request("/api/jobs/"+id+"/timeline-subtitles",{},false,[this,token](const QJsonObject&o,const QString&e){if(!e.isEmpty())emit speechFailed(token,e);else emit speechReady(token,o.value("result").toObject().toVariantMap());});
    }
    Q_INVOKABLE QString projectOutputPath(const QString &folder,QString name) const {
        name=name.trimmed();
        if(name.endsWith(".mp4",Qt::CaseInsensitive))name.chop(4);
        name.replace(QRegularExpression("[<>:\"/\\\\|?*\\x00-\\x1f]"),"_");
        name.remove(QRegularExpression("^[ .]+|[ .]+$"));
        if(name.isEmpty())name=QStringLiteral("Монтаж");
        if(name.contains(QRegularExpression("^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\\.|$)",QRegularExpression::CaseInsensitiveOption)))name.prepend("_");
        return QDir::toNativeSeparators(QDir(folder).filePath(name+".mp4"));
    }
    Q_INVOKABLE bool openRenderedMovie(const QString &id) {
        auto url=exportFileUrl(id);
        QString path=QDir::fromNativeSeparators(url.toLocalFile());
        if(path.startsWith("//?/UNC/"))path="//"+path.mid(8);
        else if(path.startsWith("//?/"))path=path.mid(4);
        url=QUrl::fromLocalFile(path);
        if(!url.isLocalFile()||QFileInfo(url.toLocalFile()).suffix().compare("mp4",Qt::CaseInsensitive)!=0)
            return false;
        return QDesktopServices::openUrl(url);
    }
    Q_INVOKABLE void exportProjectWithId(const QVariantMap &project,const QString &sourceId,const QString &name,const QString &token){
        if(busy_||!connected_){emit exportQueued(token,QString(),"Движок занят или отключён.");return;}
        busy_=true;emit busyChanged();request("/api/jobs/timeline",{{"source_id",sourceId},{"project",QJsonObject::fromVariantMap(project)},{"export_name",name}},true,[this,token](const QJsonObject&o,const QString&e){
            busy_=false;emit busyChanged();emit exportQueued(token,o.value("id").toString(),e);setNotice(e.isEmpty()?"Экспорт поставлен в очередь.":e);refresh();
        });
    }
    QVariantList sources() const { return sources_; }
    QVariantList jobs() const { return jobs_; }
    QVariantList exports() const { return exports_; }
    QVariantList savedIds() const { return savedIds_; }
    QVariantMap exportDurations() const { return exportDurations_; }
    QVariantMap components() const { return components_; }
    Q_INVOKABLE void copyDiagnosticText(const QString &text){if(text.size()<=32768)QGuiApplication::clipboard()->setText(text);}
    QVariantMap dependencies() const { return dependencies_; }
    QVariantMap browserStatus() const { return browserStatus_; }
    QVariantList moments() const {return moments_;}
    QVariantList exportPresets() const{return exportPresets_;}
    QVariantMap waveforms() const{return waveforms_;}
    Q_INVOKABLE void refreshExportPresets(const QString &source){
        if(!connected_||(!source.isEmpty()&&!validId(source)))return;
        presetSource_=source;
        const auto generation=++presetGeneration_;
        request("/api/export-presets?source_id="+source,{},false,[this,generation](const QJsonObject&o,const QString&e){
            if(generation!=presetGeneration_)return;
            if(!e.isEmpty()){setNotice(e);return;}exportPresets_=o.value("presets").toArray().toVariantList();emit exportPresetsChanged();
        });
    }
    Q_INVOKABLE void saveExportPreset(const QString &name,const QString &source,const QVariantMap &options,const QString &id,bool makeDefault){
        if((!source.isEmpty()&&!validId(source))||(!id.isEmpty()&&!validId(id)))return;
        mutate("/api/export-presets",{{"name",name},{"source_id",source},{"id",id},{"options",QJsonObject::fromVariantMap(options)},{"make_default",makeDefault}});
    }
    Q_INVOKABLE void defaultExportPreset(const QString&id){if(validId(id))mutate("/api/export-presets/"+id+"/default",{});}
    Q_INVOKABLE void deleteExportPreset(const QString&id){
        if(!connected_||busy_||!validId(id))return;
        busy_=true;emit busyChanged();
        QNetworkRequest req(base_.resolved(QUrl("/api/export-presets/"+id)));req.setTransferTimeout(10000);req.setAttribute(QNetworkRequest::RedirectPolicyAttribute,QNetworkRequest::ManualRedirectPolicy);
        auto *reply=net_.deleteResource(req);
        connect(reply,&QNetworkReply::finished,this,[this,reply]{
            auto data=QJsonDocument::fromJson(reply->readAll()).object();
            bool ok=reply->error()==QNetworkReply::NoError&&data.value("ok").toBool();
            setNotice(ok?QStringLiteral("Пресет удалён."):data.value("error").toString(reply->errorString()));
            reply->deleteLater();busy_=false;emit busyChanged();refreshExportPresets(presetSource_);
        });
    }
    Q_INVOKABLE void loadWaveform(const QString&id,bool force=false){
        if(!connected_||!validId(id)||waveformQueue_.contains(id)||waveformActive_==id||(!force&&waveforms_.contains(id)))return;
        QVariantMap source;for(const auto &v:sources_){auto s=v.toMap();if(s.value("id").toString()==id){source=s;break;}}
        if(!source.value("audio").toBool()||source.value("local_path").toString().isEmpty())return;
        // Don't automatically decode multi-hour VODs just because the editor opened.
        if(!force&&source.value("duration").toDouble()>1800)return;
        if(waveformQueue_.size()>=12)return;
        waveformQueue_.append(id);pumpWaveform();
    }
    void pumpWaveform(){
        if(!waveformActive_.isEmpty()||waveformQueue_.isEmpty()||!connected_)return;
        const auto id=waveformQueue_.takeFirst();waveformActive_=id;
        request("/api/sources/"+id+"/waveform?bins=2400",{},false,[this,id](const QJsonObject&o,const QString&e){
            waveformActive_.clear();
            if(waveforms_.size()>=24)waveforms_.remove(waveforms_.firstKey());
            QVariantMap row;if(e.isEmpty())row=o.toVariantMap();else row.insert("error",e);
            waveforms_.insert(id,row);emit waveformsChanged();pumpWaveform();
        },260000);
    }
    QVariantList reviewItems() const{return reviewItems_;}
    QVariantMap directorPlan() const{return directorPlan_;}
    Q_INVOKABLE void addVod(const QString &url){mutate("/api/sources/vod",{{"url",url},{"genre","auto"}},true);}
    Q_INVOKABLE void analysisJob(const QString &kind,const QVariantMap &options){
        static const QStringList allowed{"vod-info","download","remote-auto","analyze","monologues","director","refine-candidates","quick-export","highlight","section","batch"};
        if(!allowed.contains(kind)||!validId(options.value("source_id").toString()))return;
        mutate("/api/jobs/"+kind,QJsonObject::fromVariantMap(options));
    }
    Q_INVOKABLE void refreshReview(const QString &id){
        if(!connected_||!validId(id))return;
        if(reviewSource_!=id){reviewSource_=id;reviewItems_.clear();directorPlan_.clear();emit reviewChanged();}
        if(reviewPolling_)return;reviewPolling_=true;
        request("/api/review?source_id="+id,{},false,[this,id](const QJsonObject&o,const QString&e){reviewPolling_=false;if(id!=reviewSource_)return;if(!e.isEmpty()){setNotice(e);return;}reviewItems_=o.value("items").toArray().toVariantList();emit reviewChanged();});
        request("/api/director/plan?source_id="+id,{},false,[this,id](const QJsonObject&o,const QString&e){if(id!=reviewSource_||!e.isEmpty())return;directorPlan_=o.value("latest").toObject().value("plan").toObject().toVariantMap();emit reviewChanged();});
    }
    Q_INVOKABLE void decideMoment(const QString&source,const QString&kind,const QString&id,const QString&decision){if(validId(source)&&validId(id))mutate("/api/review/decision",{{"source_id",source},{"kind",kind},{"item_id",id},{"decision",decision}});}
    Q_INVOKABLE QUrl thumbnailUrl(const QString&id)const{return validId(id)&&!base_.isEmpty()?base_.resolved(QUrl("/api/sources/"+id+"/thumbnail")):QUrl();}
    Q_INVOKABLE QUrl exportThumbnailUrl(const QString&id)const{return validId(id)&&!base_.isEmpty()?base_.resolved(QUrl("/api/exports/"+id+"/thumbnail")):QUrl();}
    Q_INVOKABLE QUrl exportFileUrl(const QString&id)const{
        if(!validId(id))return {};
        for(const auto &value:exports_){const auto item=value.toMap();if(item.value("id").toString()==id){const QString path=item.value("path").toString();if(QFileInfo(path).isFile())return QUrl::fromLocalFile(path);}}
        return {};
    }
    Q_INVOKABLE bool copyExport(const QString&id,const QUrl&destination){
        if(!validId(id)||!destination.isLocalFile()){setNotice("Выберите локальную папку для сохранения видео.");return false;}
        const QUrl sourceUrl=exportFileUrl(id);if(!sourceUrl.isLocalFile()){setNotice("Готовый файл экспорта не найден.");return false;}
        const QString sourcePath=QFileInfo(sourceUrl.toLocalFile()).canonicalFilePath(),targetPath=QFileInfo(destination.toLocalFile()).absoluteFilePath();
        if(sourcePath.isEmpty()||targetPath.isEmpty()||sourcePath==targetPath){setNotice("Выберите другое имя или место сохранения.");return false;}
        QFile input(sourcePath);QSaveFile output(targetPath);
        if(!input.open(QIODevice::ReadOnly)||!output.open(QIODevice::WriteOnly)){setNotice("Не удалось открыть файлы для копирования.");return false;}
        while(!input.atEnd()){
            const QByteArray chunk=input.read(1024*1024);
            if(chunk.isEmpty()&&!input.atEnd()){output.cancelWriting();setNotice("Ошибка чтения готового видео.");return false;}
            if(output.write(chunk)!=chunk.size()){output.cancelWriting();setNotice("Не удалось записать готовое видео.");return false;}
        }
        if(!output.commit()){setNotice("Не удалось завершить сохранение видео.");return false;}
        setNotice("Готовое видео сохранено: "+targetPath);return true;
    }
    Q_INVOKABLE QUrl thumbnailUrlAt(const QString&id,double seconds)const{return validId(id)&&!base_.isEmpty()&&std::isfinite(seconds)&&seconds>=0?base_.resolved(QUrl("/api/sources/"+id+"/thumbnail?t="+QString::number(seconds,'f',1))):QUrl();}
    Q_INVOKABLE QUrl highlightFrame(const QString&id)const{return validId(id)&&!base_.isEmpty()?base_.resolved(QUrl("/api/highlights/"+id+"/frame")):QUrl();}
    Q_INVOKABLE void loadMoments(const QString &source){
        momentsSource_=source;moments_.clear();emit momentsChanged();
        if(!connected_||!validId(source))return;
        request("/api/highlights?source_id="+source,{},false,[this,source](const QJsonObject&o,const QString&e){if(source!=momentsSource_)return;if(!e.isEmpty()){setNotice(e);return;}moments_=o.value("highlights").toArray().toVariantList();emit momentsChanged();});
    }
    Q_INVOKABLE void cleanupHistory(bool media, const QString &fingerprint) {
        const bool applying = !fingerprint.isEmpty();
        if (busy_ || !connected_) {
            emit cleanupReply(applying, {}, "Дождитесь подключения к движку и повторите.");
            return;
        }
        busy_ = true;
        emit busyChanged();
        QJsonObject body{{"media", media}};
        if (applying) {
            body.insert("confirmed", true);
            body.insert("fingerprint", fingerprint);
        }
        request(applying ? "/api/history/clear" : "/api/history/preview", body, true,
                [this, applying](const QJsonObject &o, const QString &error) {
            busy_ = false;
            emit busyChanged();
            if (applying && error.isEmpty()) {
                setNotice(QString("Очистка завершена. Работ удалено %1, файлов %2.")
                          .arg(o.value("jobs").toInt()).arg(o.value("removed").toInt()));
                refresh();
            }
            emit cleanupReply(applying, o.toVariantMap(), error);
        });
    }
    Q_INVOKABLE void deleteProduction(const QString &id){if(validId(id))mutate("/api/production/jobs/delete",{{"job_id",id},{"confirmed",true}});}
    bool connected() const { return connected_; }
    bool busy() const { return busy_; }
    QString notice() const { return notice_; }
    Q_INVOKABLE QUrl mediaUrl(const QString &id, bool output = false) const {
        if (!QRegularExpression(QStringLiteral("^[a-f0-9]{12}$")).match(id).hasMatch()) return {};
        // Use the canonical local media catalog when available. Starting and
        // seeking independent layers must not contend with thumbnail requests.
        const auto &catalog=output?exports_:sources_;
        for(const auto &row:catalog){
            const auto m=row.toMap();
            if(m.value("id").toString()!=id)continue;
            const auto path=m.value(output?"path":"local_path").toString();
            if(!path.isEmpty()&&QDir::isAbsolutePath(path)&&!path.startsWith("//")&&!path.startsWith("\\\\"))
                return QUrl::fromLocalFile(path);
            break;
        }
        return base_.resolved(QUrl(QStringLiteral("/api/") + (output ? "exports/" : "sources/") + id + "/video"));
    }
    Q_INVOKABLE void refresh() {
        if (polling_ || base_.isEmpty()) return;
        polling_ = true;
        request("/api/jobs/status", {}, false, [this](const QJsonObject &o, const QString &error) {
            polling_ = false;
            if (!error.isEmpty()) { connected_ = false; if (!busy_) setNotice("Нет связи с локальным движком: "+error); qWarning().noquote()<<"Loopback status:"<<error; emit stateChanged(); return; }
            const auto s = o.value("sources").toArray().toVariantList();
            const auto j = o.value("jobs").toArray().toVariantList();
            const auto e = o.value("exports").toArray().toVariantList();
            const auto pinned = o.value("saved_export_ids").toArray().toVariantList();
            const bool newExports = e != exports_, newPins = pinned != savedIds_;
            const bool changed = !connected_ || s != sources_ || j != jobs_ || newExports || newPins;
            if(!connected_&&!busy_)setNotice("Движок подключён.");
            connected_ = true; sources_ = s; jobs_ = j; exports_ = e; savedIds_ = pinned;
            const auto times = o.value("export_durations").toObject().toVariantMap();
            if(times != exportDurations_) { exportDurations_ = times; emit exportDurationsChanged(); }
            if(newExports)emit exportsChanged();
            if(newPins)emit savedIdsChanged();
            if (changed) emit stateChanged();
        });
    }
    Q_INVOKABLE void refreshAi(){
        refreshComponents();
        if(base_.isEmpty()||aiPolling_)return;
        aiPolling_=true;
        request("/api/state",{},false,[this](const QJsonObject&o,const QString&e){aiPolling_=false;if(!e.isEmpty()){qWarning().noquote()<<"AI state:"<<e;return;}dependencies_=o.value("dependencies").toObject().toVariantMap();browserStatus_=o.value("browser_capture").toObject().toVariantMap();emit componentsChanged();});
    }
    Q_INVOKABLE void refreshComponents() {
        if (componentsPolling_ || base_.isEmpty()) return;
        componentsPolling_ = true;
        request("/api/components/status", {}, false, [this](const QJsonObject &o, const QString &error) {
            componentsPolling_ = false;
            if (!error.isEmpty()) {auto next=components_;next["poll_error"]=error;if(next!=components_){components_=next;emit componentsChanged();}componentPoll_.setInterval(4000);return;}
            auto value = o.value("components").toObject().toVariantMap();
            const auto phase=value.value("phase").toString();componentPoll_.setInterval(phase=="running"||phase=="checking"?1200:8000);
            if (value != components_) { const bool changedRevision=value.value("revision")!=components_.value("revision");components_ = value; emit componentsChanged();if(changedRevision)refreshAi(); }
        });
    }
    Q_INVOKABLE void requestCamera(const QVariantMap &options, const QString &token) {
        if (!connected_) { emit cameraFailed(token, "Движок не подключён."); return; }
        request("/api/production/webcam-preview", QJsonObject::fromVariantMap(options), true,
            [this, token](const QJsonObject &o, const QString &error) {
                if (!error.isEmpty()) {
                    emit cameraFailed(token,error);
                    return;
                }
                const QString id=o.value("id").toString();
                if(!QRegularExpression("^[a-f0-9]{12}$").match(id).hasMatch()) {
                    emit cameraFailed(token,QStringLiteral("Сервер не вернул ID задачи предпросмотра."));
                    return;
                }
                emit cameraQueued(token,id);
                refresh();
            });
    }
    Q_INVOKABLE void cameraStatus(const QString &id, const QString &token) {
        if (!QRegularExpression("^[a-f0-9]{12}$").match(id).hasMatch()) {
            emit cameraStatusFailed(token,id,QStringLiteral("Некорректный ID задачи предпросмотра."));
            return;
        }
        request("/api/jobs/status",{},false,[this,id,token](const QJsonObject&o,const QString&error) {
            if(!error.isEmpty()) {
                emit cameraStatusFailed(token,id,error);
                return;
            }
            const auto jobs=o.value("jobs").toArray();
            for(const auto &value:jobs) {
                const auto job=value.toObject();
                if(job.value("id").toString()==id) {
                    emit cameraStatusReady(token,id,job.toVariantMap());
                    return;
                }
            }
            QVariantMap pending;
            pending.insert(QStringLiteral("status"),QStringLiteral("queued"));
            pending.insert(QStringLiteral("message"),QStringLiteral("Ожидаем появления задачи в очереди"));
            pending.insert(QStringLiteral("progress"),0);
            emit cameraStatusReady(token,id,pending);
        });
    }
    Q_INVOKABLE void cameraResult(const QString &id, const QString &token) {
        if (!QRegularExpression("^[a-f0-9]{12}$").match(id).hasMatch()) return;
        request("/api/jobs/"+id+"/smart-reframe", {}, false, [this,token](const QJsonObject &o,const QString &error) {
            if (!error.isEmpty()) emit cameraFailed(token,error);
            else emit cameraReady(token,o.value("result").toObject().toVariantMap());
        });
    }
    Q_INVOKABLE void cancelCamera(const QString &id) {
        if (!QRegularExpression("^[a-f0-9]{12}$").match(id).hasMatch()) return;
        request("/api/jobs/cancel", {{"job_id",id}}, true, [this](const QJsonObject &,const QString &){refresh();});
    }
    Q_INVOKABLE void installComponent(const QString &component, const QString &model) {
        mutate("/api/components/install", {{"component",component},{"model",model}});
    }
    Q_INVOKABLE void importLocal(const QUrl &file) {
        if (!file.isLocalFile()) { setNotice("Выберите локальный файл."); return; }
        mutate("/api/sources/local", {{"path", file.toLocalFile()}, {"genre", "mixed"}}, true);
    }
    Q_INVOKABLE void importEditor(const QUrl &file) {
        if (!file.isLocalFile()) { setNotice("Выберите локальный файл."); return; }
        mutate("/api/editor/import-local", {{"path", file.toLocalFile()}}, true);
    }
    Q_INVOKABLE void resultForBatch(const QString &id,const QString &token){
        if(!connected_||busy_||!validId(id)){emit batchSourceReady(token,{},QStringLiteral("Результат недоступен."));return;}
        busy_=true;emit busyChanged();setNotice("Подготовка готового видео…");
        request("/api/sources/from-result",{{"kind","export"},{"id",id},{"published",true}},true,[this,token](const QJsonObject&o,const QString&e){
            busy_=false;emit busyChanged();
            const auto s=o.value("source").toObject().toVariantMap();
            QString error=e;if(error.isEmpty()&&!validId(s.value("id").toString()))error="Некорректный исходник.";
            setNotice(error.isEmpty()?QStringLiteral("Готовое видео добавлено в медиатеку."):error);
            emit batchSourceReady(token,s,error);refresh();
        });
    }
    Q_INVOKABLE void previewBatchPlan(const QVariantMap&options,const QString&token){
        if(!connected_){emit batchPlanReady(token,{},QStringLiteral("Движок недоступен."));return;}
        request("/api/batch/plan",QJsonObject::fromVariantMap(options),true,[this,token](const QJsonObject&o,const QString&e){emit batchPlanReady(token,o.toVariantMap(),e);});
    }
    Q_INVOKABLE void resultToSource(const QString &id) {
        mutate("/api/sources/from-result", {{"kind","export"},{"id",id}}, true);
    }
    Q_INVOKABLE void exportProject(const QVariantMap &project, const QString &sourceId, const QString &name) {
        mutate("/api/jobs/timeline", {{"source_id",sourceId},{"project",QJsonObject::fromVariantMap(project)},{"export_name",name}});
    }
    Q_INVOKABLE bool writeProject(const QUrl &url, const QString &json) {
        if (!url.isLocalFile() || json.size() > 5000000 || !QJsonDocument::fromJson(json.toUtf8()).isObject()) { setNotice("Некорректный файл проекта."); return false; }
        if(!url.toLocalFile().endsWith(".clipper.json",Qt::CaseInsensitive)){
            setNotice("Сохраните проект с расширением .clipper.json.");return false;
        }
        const auto dest=QFileInfo(url.toLocalFile());
        for(const auto &item:sources_){
            const auto path=item.toMap().value("local_path").toString();
            if(!path.isEmpty()&&dest==QFileInfo(path)){setNotice("Выберите другое имя. Это исходный файл.");return false;}
        }
        QSaveFile file(url.toLocalFile());
        const auto data = json.toUtf8();
        if (!file.open(QIODevice::WriteOnly) || file.write(data) != data.size() || !file.commit()) { setNotice("Не удалось сохранить проект: " + file.errorString()); return false; }
        setNotice("Проект сохранён."); return true;
    }
    Q_INVOKABLE QString readProject(const QUrl &url) {
        if (!url.isLocalFile()) return {};
        QFile file(url.toLocalFile());
        if (!file.open(QIODevice::ReadOnly) || file.size() > 5000000) { setNotice("Не удалось открыть проект."); return {}; }
        const auto data = file.readAll();
        if (!QJsonDocument::fromJson(data).isObject()) { setNotice("Неверный JSON проекта."); return {}; }
        return QString::fromUtf8(data);
    }
    Q_INVOKABLE void segmentBatch(const QVariantMap &options){mutate("/api/jobs/segment-batch",QJsonObject::fromVariantMap(options));}
    Q_INVOKABLE void produce(const QVariantMap &options, const QVariantMap &profile) {
        mutate("/api/production/start", QJsonObject::fromVariantMap(options),false,profile);
    }
    Q_INVOKABLE void cancel(const QString &id) { mutate("/api/jobs/cancel", {{"job_id",id}}); }
    Q_INVOKABLE void retry(const QString &id) { mutate("/api/jobs/retry", {{"job_id",id}}); }
    Q_INVOKABLE void saveShorts(const QVariantList &ids) {
        if (ids.isEmpty() || ids.size() > 100) { setNotice("Выберите от 1 до 100 Shorts."); return; }
        mutate("/api/library/save-shorts", {{"export_ids", QJsonArray::fromVariantList(ids)}});
    }
    Q_INVOKABLE void deleteSource(const QString&id){
        if(!connected_||busy_||!validId(id))return;
        busy_=true;emit busyChanged();
        QNetworkRequest req(base_.resolved(QUrl("/api/sources/"+id)));req.setTransferTimeout(10000);req.setAttribute(QNetworkRequest::RedirectPolicyAttribute,QNetworkRequest::ManualRedirectPolicy);
        auto *reply=net_.deleteResource(req);
        connect(reply,&QNetworkReply::finished,this,[this,reply]{
            auto data=QJsonDocument::fromJson(reply->readAll()).object();
            bool ok=reply->error()==QNetworkReply::NoError&&data.value("ok").toBool();
            setNotice(ok?QStringLiteral("Исходник удалён из медиатеки. Файл сохранён."):data.value("error").toString(reply->errorString()));
            reply->deleteLater();busy_=false;emit busyChanged();refresh();
        });
    }
    Q_INVOKABLE void unpin(const QString &id) {
        mutate("/api/library/unpin", {{"source_id",id},{"confirmed",true}});
    }
    QVariantMap uiPreferences()const{return uiPreferences_;}
    bool lightTheme()const{return uiPreferences_.value("theme").toString()=="light";}
    Q_INVOKABLE void saveUiPreferences(const QVariantMap&patch){
        auto next=uiPreferences_;for(auto it=patch.cbegin();it!=patch.cend();++it)next.insert(it.key(),it.value());
        next=checkedUiPreferences(next);if(next==uiPreferences_)return;
        auto path=uiPreferencesPath();if(!path.isEmpty()){
            auto bytes=QJsonDocument(QJsonObject::fromVariantMap(next)).toJson(QJsonDocument::Compact);QSaveFile file(path);
            if(!file.open(QIODevice::WriteOnly)||file.write(bytes)!=bytes.size()||!file.commit()){setNotice("Не удалось сохранить настройки интерфейса.");return;}
        }
        uiPreferences_=next;emit uiPreferencesChanged();
    }
    // A player's position may already be at a seek target while an older
    // image is still on the sink. Read the PTS without copying the pixels.
    Q_INVOKABLE double frameTimeMs(QObject *output) const {
        const auto *sink=qobject_cast<QVideoSink*>(output);
        if (!sink) return -1;
        const QVideoFrame frame=sink->videoFrame();
        return frame.isValid() && frame.startTime()>=0 ? frame.startTime()/1000.0 : -1;
    }
    Q_INVOKABLE void restartPreviewClock(){previewClock_.start();}
    Q_INVOKABLE double previewClockSeconds()const{return previewClock_.isValid()?previewClock_.elapsed()/1000.0:0.;}
    Q_INVOKABLE QString localFolder(const QUrl &url) const { return url.isLocalFile() ? url.toLocalFile() : QString(); }
signals:
    void stateChanged();
    void exportsChanged();
    void savedIdsChanged();
    void exportDurationsChanged();
    void cleanupReply(bool applying, QVariantMap result, QString error);
    void settingsChanged();
    void productionPreferencesChanged();
    void preferencesUnavailable(const QString &reason);
    void productionSubmitted(const QString &error);
    void uiPreferencesChanged();
    void liveChanged();
    void liveRecoveryPreview(QString token,QVariantMap result,QString error);
    void productionPlanReady(QString id,QVariantMap plan,QString error);
    void captionCatalogChanged();
    void captionFontImported(QString id);
    void recordingChanged();
    void recordingSaved(QUrl file);
    void recordingDiscarded();
    void dspChanged();
    void sourceEditData(QString token,QString sourceId,QVariantMap data,QString error);
    void speechQueued(QString token,QString id);
    void speechReady(QString token,QVariantMap result);
    void speechFailed(QString token,QString error);
    void exportQueued(QString token,QString id,QString error);
    void cameraQueued(QString token,QString id);
    void cameraStatusReady(QString token,QString id,QVariantMap job);
    void cameraStatusFailed(QString token,QString id,QString error);
    void cameraReady(QString token,QVariantMap result);
    void cameraFailed(QString token,QString error);
    void componentsChanged();
    void momentsChanged();
    void exportPresetsChanged();
    void waveformsChanged();
    void exportSubtitlesLoaded(QString token,QVariantMap result,QString error);
    void exportSubtitlesSaved(QString token,QString error);
    void reviewChanged();
    void shortsSaved(QVariantList ids);
    void busyChanged();
    void noticeChanged();
    void imported(QString sourceId);
    void batchSourceReady(QString token,QVariantMap source,QString error);
    void batchPlanReady(QString token,QVariantMap result,QString error);
    void editorImported(QVariantMap source, QVariantMap editData);
private:
    static bool validId(const QString&id){return QRegularExpression("^[a-f0-9]{12}$").match(id).hasMatch();}
    void finishLive(const QString &message){liveBusy_=false;liveNotice_=message;emit liveChanged();refreshLive();}
    QVariantMap checkedUiPreferences(const QVariantMap&raw)const{
        QVariantMap p; p["theme"]=raw.value("theme").toString()=="light"?QStringLiteral("light"):QStringLiteral("dark");
        auto bounded=[&](const QString&key,double fallback,double low,double high){bool ok=false;double v=raw.value(key).toDouble(&ok);return ok&&std::isfinite(v)?std::clamp(v,low,high):fallback;};
        p["media_width"]=bounded("media_width",220,170,700);p["inspector_width"]=bounded("inspector_width",330,230,800);p["timeline_ratio"]=bounded("timeline_ratio",.36,.22,.62);
        p["media_visible"]=raw.value("media_visible",false).toBool();p["inspector_visible"]=raw.value("inspector_visible",false).toBool();
        p["gallery_mode"]=raw.value("gallery_mode",false).toBool();
        QVariantList collapsed;for(const auto &item:raw.value("collapsed_production").toList()){auto id=item.toString();if(validId(id)&&!collapsed.contains(id))collapsed.append(id);if(collapsed.size()>=300)break;}p["collapsed_production"]=collapsed;
        p["production_filter"]=int(bounded("production_filter",0,0,2));p["library_filter"]=int(bounded("library_filter",0,0,2));p["export_filter"]=int(bounded("export_filter",0,0,3));return p;
    }
    QString uiPreferencesPath()const{auto dir=qEnvironmentVariable("CLIPPER_NATIVE_DATA_DIR");return dir.isEmpty()||!QDir(dir).exists()?QString():QDir(dir).filePath("native-ui-preferences.json");}
    void loadUiPreferences(){QVariantMap raw;auto path=uiPreferencesPath();if(!path.isEmpty()){QFile file(path);if(file.open(QIODevice::ReadOnly)&&file.size()<=32768)raw=QJsonDocument::fromJson(file.readAll()).object().toVariantMap();}uiPreferences_=checkedUiPreferences(raw);}
    QString nativeDraftPath() const {
        const auto dir=qEnvironmentVariable("CLIPPER_NATIVE_DATA_DIR");
        if(dir.isEmpty()||!QDir(dir).exists())return {};
        return QDir(dir).filePath("native-workbench-draft.json");
    }
    void finishRecording(bool discard,bool notify){
        if(!recorder_)return;
        auto *r=recorder_;recorder_=nullptr;recTimer_.stop();r->stop();r->deleteLater();
        const qint64 bytes=std::max<qint64>(0,recordFile_.size()-44);const int align=recordFormat_.bytesPerFrame();
        const quint32 count=align>0&&bytes<4294967200LL?quint32(bytes-bytes%align):0;bool ok=false;
        if(count>0&&recordFile_.resize(qint64(count)+44)&&recordFile_.seek(0)){
            QDataStream ds(&recordFile_);ds.setByteOrder(QDataStream::LittleEndian);
            ds.writeRawData("RIFF",4);ds<<quint32(count+36);ds.writeRawData("WAVEfmt ",8);ds<<quint32(16);
            ds<<quint16(recordFormat_.sampleFormat()==QAudioFormat::Float?3:1)<<quint16(recordFormat_.channelCount());
            ds<<quint32(recordFormat_.sampleRate())<<quint32(recordFormat_.sampleRate()*align)<<quint16(align)<<quint16(recordFormat_.bytesPerSample()*8);
            ds.writeRawData("data",4);ds<<count;ok=ds.status()==QDataStream::Ok;
        }
        recordFile_.close();if(notify)emit recordingChanged();
        if(discard||!count){QFile::remove(recordPath_);if(notify){setNotice(discard?"Запись отменена.":"Микрофон не вернул звук.");emit recordingDiscarded();}return;}
        if(!ok){if(notify){setNotice("Не удалось завершить WAV: "+recordPath_);emit recordingDiscarded();}return;}
        if(notify){setNotice("Запись сохранена: "+recordPath_);emit recordingSaved(QUrl::fromLocalFile(recordPath_));}
    }
    using Done = std::function<void(const QJsonObject&,const QString&)>;
    void setNotice(const QString &s) { if (notice_ != s) { notice_=s; emit noticeChanged(); } }
    void mutate(const QString &path, const QJsonObject &body, bool importing = false, const QVariantMap &profile = {}) {
        if (busy_ || !connected_) return;
        busy_ = true; emit busyChanged(); setNotice("Выполняется запрос…");
        request(path, body, true, [this, importing, path, body, profile](const QJsonObject &o, const QString &error) {
            busy_ = false; emit busyChanged();
            setNotice(error.isEmpty() ? QStringLiteral("Готово. Данные обновлены.") : error);
            if (error.isEmpty() && importing) { const auto source = o.value("source").toObject(); emit imported(source.value("id").toString()); if (path != "/api/sources/local" && path != "/api/sources/vod") emit editorImported(source.toVariantMap(), o.toVariantMap()); }
            if (error.isEmpty() && path == "/api/library/save-shorts") {
                QVariantList ids; const auto saved = o.value("saved").toArray(); const auto errors = o.value("errors").toArray();
                for (const auto &v : saved) { const auto original = v.toObject().value("original").toString(); if (original.startsWith("saved:")) ids.append(original.mid(6)); }
                emit shortsSaved(ids);
                setNotice(QString("Сохранено: %1. Ошибок: %2. %3").arg(saved.size()).arg(errors.size()).arg(errors.isEmpty() ? QString() : errors.first().toObject().value("error").toString()));
            }
            if (path == "/api/components/install") {if(error.isEmpty()&&o.value("components").isObject()){components_=o.value("components").toObject().toVariantMap();emit componentsChanged();}refreshComponents();}
            if(path=="/api/review/decision"&&error.isEmpty())refreshReview(body.value("source_id").toString());
            if(path.startsWith("/api/export-presets")&&error.isEmpty())refreshExportPresets(presetSource_);
            if (path == "/api/production/start") {
                emit productionSubmitted(error);
                if (error.isEmpty() && !profile.isEmpty()) saveProductionPreferences(profile);
            }
            refresh();
        });
    }
    void request(const QString &path, const QJsonObject &body, bool post, Done done, int timeout=0) {
        QNetworkRequest req(base_.resolved(QUrl(path)));
        req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
        req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
        // Preflight may legitimately take time. Never block GUI thread.
        req.setTransferTimeout(timeout>0?timeout:(post ? 120000 : 10000));
        QNetworkReply *reply = post ? net_.post(req, QJsonDocument(body).toJson(QJsonDocument::Compact)) : net_.get(req);
        connect(reply, &QNetworkReply::finished, this, [reply, done = std::move(done)]() {
            const auto o = QJsonDocument::fromJson(reply->readAll()).object();
            QString error;
            if (reply->error() != QNetworkReply::NoError || !o.value("ok").toBool())
                error = o.value("error").toString(reply->error() != QNetworkReply::NoError ? reply->errorString() : QStringLiteral("Некорректный ответ движка"));
            reply->deleteLater();
            done(o, error);
        });
    }
    QVariantMap uiPreferences_;
    QVariantMap settings_,productionPreferences_,liveDetail_,liveBrowser_,liveCapabilities_;
    QVariantList liveSessions_;
    QString liveSelected_,liveNotice_;
    bool settingsBusy_=false,prefsLoading_=false,livePolling_=false,liveBusy_=false;
    QVariantList captionFonts_,captionPresets_;bool captionCatalogBusy_=false;
    QAudioSource *recorder_=nullptr;QFile recordFile_;QString recordPath_;QAudioFormat recordFormat_;QElapsedTimer recordClock_;QTimer recTimer_;
    QTemporaryDir dspDir_;QAudioOutput dspOutput_;QMediaPlayer dspPlayer_;bool dspBusy_=false;quint64 dspGeneration_=0;
    QElapsedTimer previewClock_;
    QUrl base_;
    QNetworkAccessManager net_;
    QTimer poll_, componentPoll_, livePoll_;
    QVariantList sources_, jobs_, exports_, savedIds_;
    QVariantMap exportDurations_;
    QVariantMap components_,dependencies_,browserStatus_;
    QVariantList exportPresets_;QString presetSource_;quint64 presetGeneration_=0;
    QVariantMap waveforms_;QStringList waveformQueue_;QString waveformActive_;
    QVariantList moments_,reviewItems_;QString momentsSource_,reviewSource_;QVariantMap directorPlan_;bool reviewPolling_=false;
    bool componentsPolling_=false,aiPolling_=false;
    bool connected_=false, busy_=false, polling_=false;
    QString notice_ = "Подключение к движку…";
};

int main(int argc, char **argv) {
    if (qEnvironmentVariableIsSet("CLIPPER_QT_LOG")) qInstallMessageHandler(smokeLog);
    QGuiApplication app(argc, argv);
    app.setApplicationName("ClipperNative");
    app.setWindowIcon(QIcon(QDir(QCoreApplication::applicationDirPath()).filePath("Clipper.ico")));
    const auto fontPath=QDir(QCoreApplication::applicationDirPath()).filePath("lib/fonts/NotoSans-Bold.ttf");
    const int fontId=QFontDatabase::addApplicationFont(fontPath);
    if(fontId>=0){
        const auto families=QFontDatabase::applicationFontFamilies(fontId);
        if(!families.isEmpty()){
            QFont f=app.font();
            if(qEnvironmentVariable("QT_QPA_PLATFORM")=="offscreen"||!QFontDatabase::families().contains("Segoe UI"))f.setFamily(families.first());else f.setFamily("Segoe UI");
            f.setWeight(QFont::Normal);app.setFont(f);
            if(!QFontMetrics(f).inFontUcs4(0x0410))qWarning("Packaged font lacks Cyrillic glyph");
        }
    }
    qmlRegisterType<NativeAudioVoice>("Clipper.Native",1,0,"NativeAudioVoice");
    QNetworkProxy::setApplicationProxy(QNetworkProxy(QNetworkProxy::NoProxy));
    QQuickStyle::setStyle("Basic");
    QCommandLineParser parser;
    parser.addHelpOption();
    parser.addOption({"backend","Loopback engine address","url"});
    parser.addOption({"smoke","Load the QML window and exit without starting jobs"});
    parser.addOption({"screenshots","Save actual Qt screenshots in smoke mode","directory"});
    parser.addOption({"connected-smoke","Check actual backend connection then exit"});
    parser.process(app);
    QUrl base(parser.value("backend"));
    const bool smoke = parser.isSet("smoke");
    if (!smoke && (base.scheme() != "http" || base.host() != "127.0.0.1" || base.port() <= 0 ||
                   !base.userInfo().isEmpty() || !base.path().isEmpty() || base.hasQuery() || base.hasFragment())) return 2;
    Backend backend(smoke ? QUrl() : base);
    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty("backend", &backend);
    engine.load(QUrl("qrc:/ui/Main.qml"));
    if (engine.rootObjects().isEmpty()) return 3;
    if (smoke && parser.isSet("screenshots")) {
        const QString dir=parser.value("screenshots");
        auto *window=qobject_cast<QQuickWindow*>(engine.rootObjects().first());
        if(!window || !QDir().mkpath(dir))return 4;
        window->resize(1400,900);
        window->show();
        auto capture=[window,dir](const QString &name){
            const auto img=window->grabWindow();
            if(img.isNull()||img.width()<960||img.height()<640)return false;
            const auto first=img.pixel(0,0);bool varied=false;
            for(int y=0;y<img.height()&&!varied;y+=13)for(int x=0;x<img.width();x+=13)if(img.pixel(x,y)!=first){varied=true;break;}
            if(!varied)return false;
            return img.save(QDir(dir).filePath(name+".png"),"PNG");
        };
        QTimer::singleShot(1200,&app,[&app,&backend,window,capture]{
            if(!capture("01-production")){app.exit(4);return;}
            window->setProperty("page",2);
            QTimer::singleShot(1200,&app,[&app,&backend,window,capture]{
                if(!capture("02-editor")){app.exit(4);return;}
                window->setProperty("page",4);
                QTimer::singleShot(900,&app,[&app,&backend,window,capture]{
                    if(!capture("03-ai")){app.exit(4);return;}
                    backend.saveUiPreferences({{"theme",QStringLiteral("light")}});window->setProperty("page",0);
                    QTimer::singleShot(900,&app,[&app,window,capture]{
                        if(!capture("04-production-light")){app.exit(4);return;}window->setProperty("page",2);
                        QTimer::singleShot(900,&app,[&app,window,capture]{if(!capture("05-editor-light")){app.exit(4);return;}window->setProperty("page",4);
                            QTimer::singleShot(900,&app,[&app,capture]{app.exit(capture("06-ai-light")?0:4);});});
                    });
                });
            });
        });
    } else if (smoke) QTimer::singleShot(500, &app,[&app,&engine]{QVariant result;bool ok=QMetaObject::invokeMethod(engine.rootObjects().first(),"uiSmoke",Q_RETURN_ARG(QVariant,result));app.exit(ok&&result.toBool()?0:6);});
    if(parser.isSet("connected-smoke")) {
        // A cold /api/state may still be probing FFmpeg on slower machines.
        auto *probe=new QTimer(&app);
        probe->setInterval(500);
        QObject::connect(probe,&QTimer::timeout,&app,[&app,&backend,fontId,tries=0]() mutable {
            ++tries;
            const auto ffmpeg=backend.dependencies().value("ffmpeg");
            if (backend.connected() && ffmpeg.isValid() && ffmpeg.toBool() && fontId>=0) {
                app.exit(0);
                return;
            }
            if (tries>=50 || (backend.connected() && ffmpeg.isValid())) {
                qWarning()<<"Startup check failed. Backend"<<backend.connected()<<"font"<<fontId<<"FFmpeg"<<ffmpeg;
                app.exit(5);
            } else if (tries%10==1) backend.refreshAi();
        });
        probe->start();
    }
    return app.exec();
}
#include "qt_main.moc"
