#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QTimer>
#include <QUrl>
#include <QRegularExpression>
#include <QVariantMap>
#include <QCommandLineParser>
#include <functional>
#include <QFile>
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
    Q_PROPERTY(QVariantList exports READ exports NOTIFY stateChanged)
    Q_PROPERTY(QVariantList savedIds READ savedIds NOTIFY stateChanged)
    Q_PROPERTY(QVariantMap components READ components NOTIFY componentsChanged)
    Q_PROPERTY(QVariantList captionFonts READ captionFonts NOTIFY captionCatalogChanged)
    Q_PROPERTY(QVariantList captionPresets READ captionPresets NOTIFY captionCatalogChanged)
    Q_PROPERTY(bool recording READ recording NOTIFY recordingChanged)
    Q_PROPERTY(int recordingSeconds READ recordingSeconds NOTIFY recordingChanged)
    Q_PROPERTY(bool dspBusy READ dspBusy NOTIFY dspChanged)
    Q_PROPERTY(bool dspPlaying READ dspPlaying NOTIFY dspChanged)
    Q_PROPERTY(bool connected READ connected NOTIFY stateChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString notice READ notice NOTIFY noticeChanged)
public:
    explicit Backend(QUrl base, QObject *parent = nullptr) : QObject(parent), base_(base), net_(this) {
        dspPlayer_.setAudioOutput(&dspOutput_);
        connect(&dspPlayer_,&QMediaPlayer::playbackStateChanged,this,[this]{emit dspChanged();});
        connect(&dspPlayer_,&QMediaPlayer::errorOccurred,this,[this](QMediaPlayer::Error,const QString&e){setNotice(e);emit dspChanged();});
        recTimer_.setInterval(250);connect(&recTimer_,&QTimer::timeout,this,[this]{emit recordingChanged();if(recordingSeconds()>=1800)stopRecording(false);});
        poll_.setInterval(2500);
        componentPoll_.setInterval(8000);
        connect(&componentPoll_, &QTimer::timeout, this, &Backend::refreshComponents);
        connect(&poll_, &QTimer::timeout, this, &Backend::refresh);
        if (base_.isValid() && !base_.isEmpty()) { poll_.start(); componentPoll_.start(); QTimer::singleShot(0, this, &Backend::refresh); QTimer::singleShot(0, this, &Backend::refreshComponents); }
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
    Q_INVOKABLE void requestSpeech(const QVariantMap &project,const QString &sourceId,const QString &model,const QString &action,const QString &token){
        if(!connected_){emit speechFailed(token,"Движок не подключён.");return;}
        request("/api/jobs/timeline-subtitles",{{"project",QJsonObject::fromVariantMap(project)},{"source_id",sourceId},{"whisper_model",model},{"speech_action",action}},true,
            [this,token](const QJsonObject&o,const QString&e){if(!e.isEmpty())emit speechFailed(token,e);else{emit speechQueued(token,o.value("id").toString());refresh();}});
    }
    Q_INVOKABLE void speechResult(const QString &id,const QString &token){
        if(!QRegularExpression("^[a-f0-9]{12}$").match(id).hasMatch())return;
        request("/api/jobs/"+id+"/timeline-subtitles",{},false,[this,token](const QJsonObject&o,const QString&e){if(!e.isEmpty())emit speechFailed(token,e);else emit speechReady(token,o.value("result").toObject().toVariantMap());});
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
    QVariantMap components() const { return components_; }
    bool connected() const { return connected_; }
    bool busy() const { return busy_; }
    QString notice() const { return notice_; }
    Q_INVOKABLE QUrl mediaUrl(const QString &id, bool output = false) const {
        if (!QRegularExpression(QStringLiteral("^[a-f0-9]{12}$")).match(id).hasMatch()) return {};
        return base_.resolved(QUrl(QStringLiteral("/api/") + (output ? "exports/" : "sources/") + id + "/video"));
    }
    Q_INVOKABLE void refresh() {
        if (polling_ || base_.isEmpty()) return;
        polling_ = true;
        request("/api/jobs/status", {}, false, [this](const QJsonObject &o, const QString &error) {
            polling_ = false;
            if (!error.isEmpty()) { connected_ = false; if (!busy_) setNotice(error); emit stateChanged(); return; }
            const auto s = o.value("sources").toArray().toVariantList();
            const auto j = o.value("jobs").toArray().toVariantList();
            const auto e = o.value("exports").toArray().toVariantList();
            const auto pinned = o.value("saved_export_ids").toArray().toVariantList();
            const bool changed = !connected_ || s != sources_ || j != jobs_ || e != exports_ || pinned != savedIds_;
            connected_ = true; sources_ = s; jobs_ = j; exports_ = e; savedIds_ = pinned;
            if (changed) emit stateChanged();
        });
    }
    Q_INVOKABLE void refreshComponents() {
        if (componentsPolling_ || base_.isEmpty()) return;
        componentsPolling_ = true;
        request("/api/components/status", {}, false, [this](const QJsonObject &o, const QString &error) {
            componentsPolling_ = false;
            if (!error.isEmpty()) return;
            const auto value = o.value("components").toObject().toVariantMap();
            if (value != components_) { components_ = value; emit componentsChanged(); }
        });
    }
    Q_INVOKABLE void requestCamera(const QVariantMap &options, const QString &token) {
        if (!connected_) { emit cameraFailed(token, "Движок не подключён."); return; }
        request("/api/production/webcam-preview", QJsonObject::fromVariantMap(options), true,
            [this, token](const QJsonObject &o, const QString &error) {
                if (!error.isEmpty()) emit cameraFailed(token,error);
                else { emit cameraQueued(token,o.value("id").toString()); refresh(); }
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
    Q_INVOKABLE void resultToSource(const QString &id) {
        mutate("/api/sources/from-result", {{"kind","export"},{"id",id}}, true);
    }
    Q_INVOKABLE void exportProject(const QVariantMap &project, const QString &sourceId, const QString &name) {
        mutate("/api/jobs/timeline", {{"source_id",sourceId},{"project",QJsonObject::fromVariantMap(project)},{"export_name",name}});
    }
    Q_INVOKABLE bool writeProject(const QUrl &url, const QString &json) {
        if (!url.isLocalFile() || json.size() > 5000000 || !QJsonDocument::fromJson(json.toUtf8()).isObject()) { setNotice("Некорректный файл проекта."); return false; }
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
    Q_INVOKABLE void produce(const QVariantMap &options) {
        mutate("/api/production/start", QJsonObject::fromVariantMap(options));
    }
    Q_INVOKABLE void cancel(const QString &id) { mutate("/api/jobs/cancel", {{"job_id",id}}); }
    Q_INVOKABLE void retry(const QString &id) { mutate("/api/jobs/retry", {{"job_id",id}}); }
    Q_INVOKABLE void saveShorts(const QVariantList &ids) {
        if (ids.isEmpty() || ids.size() > 100) { setNotice("Выберите от 1 до 100 Shorts."); return; }
        mutate("/api/library/save-shorts", {{"export_ids", QJsonArray::fromVariantList(ids)}});
    }
    Q_INVOKABLE void unpin(const QString &id) {
        mutate("/api/library/unpin", {{"source_id",id},{"confirmed",true}});
    }
    Q_INVOKABLE QString localFolder(const QUrl &url) const { return url.isLocalFile() ? url.toLocalFile() : QString(); }
signals:
    void stateChanged();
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
    void cameraReady(QString token,QVariantMap result);
    void cameraFailed(QString token,QString error);
    void componentsChanged();
    void shortsSaved(QVariantList ids);
    void busyChanged();
    void noticeChanged();
    void imported(QString sourceId);
    void editorImported(QVariantMap source, QVariantMap editData);
private:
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
    void mutate(const QString &path, const QJsonObject &body, bool importing = false) {
        if (busy_ || !connected_) return;
        busy_ = true; emit busyChanged(); setNotice("Выполняется запрос…");
        request(path, body, true, [this, importing, path](const QJsonObject &o, const QString &error) {
            busy_ = false; emit busyChanged();
            setNotice(error.isEmpty() ? QStringLiteral("Готово. Данные обновлены.") : error);
            if (error.isEmpty() && importing) { const auto source = o.value("source").toObject(); emit imported(source.value("id").toString()); if (path != "/api/sources/local") emit editorImported(source.toVariantMap(), o.toVariantMap()); }
            if (error.isEmpty() && path == "/api/library/save-shorts") {
                QVariantList ids; const auto saved = o.value("saved").toArray(); const auto errors = o.value("errors").toArray();
                for (const auto &v : saved) { const auto original = v.toObject().value("original").toString(); if (original.startsWith("saved:")) ids.append(original.mid(6)); }
                emit shortsSaved(ids);
                setNotice(QString("Сохранено: %1. Ошибок: %2. %3").arg(saved.size()).arg(errors.size()).arg(errors.isEmpty() ? QString() : errors.first().toObject().value("error").toString()));
            }
            if (path == "/api/components/install") refreshComponents();
            refresh();
        });
    }
    void request(const QString &path, const QJsonObject &body, bool post, Done done) {
        QNetworkRequest req(base_.resolved(QUrl(path)));
        req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
        req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
        // Preflight may legitimately take time. Never block GUI thread.
        req.setTransferTimeout(post ? 120000 : 10000);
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
    QVariantList captionFonts_,captionPresets_;bool captionCatalogBusy_=false;
    QAudioSource *recorder_=nullptr;QFile recordFile_;QString recordPath_;QAudioFormat recordFormat_;QElapsedTimer recordClock_;QTimer recTimer_;
    QTemporaryDir dspDir_;QAudioOutput dspOutput_;QMediaPlayer dspPlayer_;bool dspBusy_=false;quint64 dspGeneration_=0;
    QUrl base_;
    QNetworkAccessManager net_;
    QTimer poll_, componentPoll_;
    QVariantList sources_, jobs_, exports_, savedIds_;
    QVariantMap components_;
    bool componentsPolling_=false;
    bool connected_=false, busy_=false, polling_=false;
    QString notice_ = "Подключение к движку…";
};

int main(int argc, char **argv) {
    if (qEnvironmentVariableIsSet("CLIPPER_QT_LOG")) qInstallMessageHandler(smokeLog);
    QGuiApplication app(argc, argv);
    app.setApplicationName("ClipperNative");
    qmlRegisterType<NativeAudioVoice>("Clipper.Native",1,0,"NativeAudioVoice");
    QQuickStyle::setStyle("Fusion");
    QCommandLineParser parser;
    parser.addHelpOption();
    parser.addOption({"backend","Loopback engine address","url"});
    parser.addOption({"smoke","Load the QML window and exit without starting jobs"});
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
    if (smoke) QTimer::singleShot(500, &app, &QCoreApplication::quit);
    return app.exec();
}
#include "qt_main.moc"
