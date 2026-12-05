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

static void smokeLog(QtMsgType type, const QMessageLogContext &, const QString &msg) {
    static QMutex mutex; QMutexLocker lock(&mutex);
    QFile f(qEnvironmentVariable("CLIPPER_QT_LOG"));
    if (f.open(QIODevice::WriteOnly | QIODevice::Append)) { f.write(msg.toUtf8()); f.write("\n"); }
    if (type == QtFatalMsg) std::abort();
}


class Backend final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList sources READ sources NOTIFY stateChanged)
    Q_PROPERTY(QVariantList jobs READ jobs NOTIFY stateChanged)
    Q_PROPERTY(QVariantList exports READ exports NOTIFY stateChanged)
    Q_PROPERTY(QVariantList savedIds READ savedIds NOTIFY stateChanged)
    Q_PROPERTY(QVariantMap components READ components NOTIFY componentsChanged)
    Q_PROPERTY(bool connected READ connected NOTIFY stateChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString notice READ notice NOTIFY noticeChanged)
public:
    explicit Backend(QUrl base, QObject *parent = nullptr) : QObject(parent), base_(base), net_(this) {
        poll_.setInterval(2500);
        componentPoll_.setInterval(8000);
        connect(&componentPoll_, &QTimer::timeout, this, &Backend::refreshComponents);
        connect(&poll_, &QTimer::timeout, this, &Backend::refresh);
        if (base_.isValid() && !base_.isEmpty()) { poll_.start(); componentPoll_.start(); QTimer::singleShot(0, this, &Backend::refresh); QTimer::singleShot(0, this, &Backend::refreshComponents); }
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
