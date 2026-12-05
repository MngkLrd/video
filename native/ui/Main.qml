import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtMultimedia

ApplicationWindow {
    id: win
    visible: true
    width: 1400
    height: 900
    minimumWidth: 960
    minimumHeight: 640
    title: "Clipper · Native 0.50.0 alpha"
    color: "#15171b"
    palette.window: "#15171b"
    palette.windowText: "#e5e8ed"
    palette.base: "#20242b"
    palette.alternateBase: "#282d35"
    palette.text: "#e5e8ed"
    palette.button: "#2b3038"
    palette.buttonText: "#e5e8ed"
    palette.highlight: "#62d6c6"
    palette.highlightedText: "#102421"
    property int page: 0
    property string selectedId: ""
    property string previewId: ""
    property bool previewExport: false
    property string previewTitle: ""
    readonly property color accent: "#62d6c6"
    readonly property color muted: "#a1a9b5"
    readonly property color panel: "#202329"
    readonly property color borderColor: "#343941"

    component Heading: Label {
        font.pixelSize: 21
        font.weight: Font.DemiBold
        color: "#f1f3f5"
    }
    component Hint: Label {
        color: win.muted
        font.pixelSize: 13
        wrapMode: Text.WordWrap
    }
    component ActionButton: Button {
        id: action
        property bool primary: false
        font.pixelSize: 14
        font.weight: primary ? Font.DemiBold : Font.Normal
        implicitHeight: 38
        leftPadding: 16
        rightPadding: 16
        background: Rectangle {
            radius: 7
            color: !action.enabled ? "#30343b" : action.primary ? (action.hovered ? "#8ae4d7" : win.accent)
                    : action.down ? "#404750" : action.hovered ? "#353c45" : "#292e35"
            border.color: action.primary && action.enabled ? color : win.borderColor
        }
        contentItem: Label {
            text: action.text
            color: !action.enabled ? "#8a929c" : action.primary ? "#102421" : "#eef0f3"
            font: action.font
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }
    function navigate(p) {
        if (p !== 2) player.pause()
        page = p
    }
    function showPreview(id, name, output) {
        player.stop()
        previewId = id
        previewTitle = name
        previewExport = output
        page = 2
    }
    function timecode(value) {
        let s = Math.max(0, Math.floor(value / 1000))
        return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0")
    }
    function rangeValue(value) {
        let t = value.trim()
        if (!t.length) return null
        if (!/^\d+(?::[0-5]?\d){0,2}$/.test(t)) return NaN
        let n = 0
        for (let part of t.split(":")) n = n * 60 + Number(part)
        return n
    }
    FileDialog {
        id: fileDialog
        title: "Добавить видео"
        nameFilters: ["Видео (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts)", "Все файлы (*)"]
        onAccepted: backend.importLocal(selectedFile)
    }
    Connections {
        target: backend
        function onImported(sourceId) {
            win.selectedId = sourceId
            sourceMode.currentIndex = 1
        }
    }
    header: Rectangle {
        height: 64
        color: "#1d2025"
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 20
            anchors.rightMargin: 20
            spacing: 10
            Rectangle {
                width: 32; height: 32; radius: 8; color: win.accent
                Label { anchors.centerIn: parent; text: "C"; font.pixelSize: 21; font.bold: true; color: "#152b28" }
            }
            Label { text: "Clipper"; font.pixelSize: 22; font.bold: true; color: "#f1f3f5" }
            Item { Layout.fillWidth: true }
            Repeater {
                model: ["Создать", "Медиатека", "Монтаж", "Очередь"]
                delegate: ActionButton {
                    required property int index
                    required property string modelData
                    text: modelData
                    primary: win.page === index
                    onClicked: win.navigate(index)
                }
            }
            Item { Layout.fillWidth: true }
            Rectangle {
                width: 8; height: 8; radius: 4
                color: backend.connected ? win.accent : "#c49b58"
            }
            Hint { text: backend.connected ? "Движок подключён" : "Нет соединения" }
        }
    }

    StackLayout {
        anchors.fill: parent
        anchors.margins: 20
        currentIndex: win.page
        Item {
            RowLayout {
                anchors.fill: parent
                spacing: 18
                Rectangle {
                    Layout.preferredWidth: 470
                    Layout.fillHeight: true
                    color: win.panel; radius: 12; border.color: win.borderColor
                    ScrollView {
                        anchors.fill: parent
                        anchors.margins: 20
                        clip: true
                        contentWidth: availableWidth
                        ColumnLayout {
                            width: parent.width
                            spacing: 12
                            Heading { text: "Новая нарезка" }
                            Hint { Layout.fillWidth: true; text: "Выберите источник, формат и параметры. Движок подготовит видео автоматически." }
                            Label { text: "Источник"; font.bold: true }
                            ComboBox { id: sourceMode; Layout.fillWidth: true; model: ["Twitch VOD", "Медиатека"] }
                            TextField {
                                id: vod
                                Layout.fillWidth: true
                                visible: sourceMode.currentIndex === 0
                                placeholderText: "https://www.twitch.tv/videos/…"
                                selectByMouse: true
                            }
                            ActionButton {
                                visible: sourceMode.currentIndex === 1
                                Layout.fillWidth: true
                                enabled: backend.connected && !backend.busy
                                text: "Добавить локальное видео"
                                onClicked: fileDialog.open()
                            }
                            ComboBox {
                                id: sourceSelect
                                visible: sourceMode.currentIndex === 1
                                Layout.fillWidth: true
                                model: backend.sources.filter(s => s.kind === "vod" || (s.local_path && s.status === "ready" && s.kind !== "editor_audio" && s.kind !== "editor_image"))
                                textRole: "name"
                                valueRole: "id"
                                onActivated: win.selectedId = currentValue
                                onModelChanged: {
                                    let i = indexOfValue(win.selectedId)
                                    if (i >= 0) currentIndex = i
                                }
                            }
                            Label { text: "Диапазон анализа"; font.bold: true }
                            RowLayout {
                                TextField { id: startTime; Layout.fillWidth: true; placeholderText: "Начало 00:00:00" }
                                TextField { id: endTime; Layout.fillWidth: true; placeholderText: "Конец 00:00:00" }
                            }
                            Label { text: "Результат"; font.bold: true }
                            ComboBox { id: output; Layout.fillWidth: true; model: ["Shorts · 9:16", "Длинное видео · 16:9", "Оба формата"] }
                            RowLayout {
                                visible: output.currentIndex !== 1
                                Label { text: "Количество Shorts" }
                                SpinBox { id: count; from: 1; to: 20; value: 5; editable: true }
                            }
                            RowLayout {
                                visible: output.currentIndex !== 1
                                Label { text: "Длительность, сек." }
                                SpinBox { id: minShort; from: 3; to: 600; value: 15; editable: true }
                                Label { text: "–" }
                                SpinBox { id: maxShort; from: 3; to: 600; value: 60; editable: true }
                            }
                            RowLayout {
                                visible: output.currentIndex !== 0
                                Label { text: "Длинное видео, мин." }
                                SpinBox { id: minutes; from: 1; to: 240; value: 20; editable: true }
                            }
                            Label { text: "Анализ"; font.bold: true }
                            ComboBox { id: analysis; Layout.fillWidth: true; model: ["Автоматически", "Быстрый", "Речь", "Смысловой Qwen"] }
                            TextField { id: brief; Layout.fillWidth: true; visible: analysis.currentIndex === 3; placeholderText: "Какие моменты искать (необязательно)"; maximumLength: 500 }
                            RowLayout {
                                Label { text: "Разрешение" }
                                ComboBox { id: resolution; model: ["720p", "1080p"]; currentIndex: 1; Layout.fillWidth: true }
                            }
                            CheckBox { id: captions; text: "Автоматические субтитры"; visible: output.currentIndex !== 1 }
                            CheckBox { id: pacing; text: "Убрать затянутые паузы"; visible: output.currentIndex !== 1 }
                            CheckBox { id: censor; text: "Приглушить ненормативную лексику" }
                            CheckBox { id: webcam; text: "Автоматически найти вебкамеру"; visible: output.currentIndex !== 1 }
                            Hint { id: validation; Layout.fillWidth: true; visible: text.length > 0; color: "#e8b17b"; text: "" }
                            ActionButton {
                                Layout.fillWidth: true
                                primary: true
                                text: backend.busy ? "Выполняется запрос…" : "Начать нарезку"
                                enabled: backend.connected && !backend.busy
                                onClicked: {
                                    validation.text = ""
                                    let a = win.rangeValue(startTime.text), b = win.rangeValue(endTime.text)
                                    if (isNaN(a) || isNaN(b) || (b !== null && b - (a || 0) < 3)) {
                                        validation.text = "Проверьте диапазон анализа."; return
                                    }
                                    if (output.currentIndex !== 1 && minShort.value > maxShort.value) {
                                        validation.text = "Минимум больше максимума."; return
                                    }
                                    let p = {output: ["shorts", "long", "both"][output.currentIndex],
                                             analysis: ["auto", "fast", "speech", "semantic"][analysis.currentIndex],
                                             target_minutes: minutes.value, short_count: count.value,
                                             short_min_seconds: minShort.value, short_max_seconds: maxShort.value,
                                             resolution: resolution.currentIndex ? 1080 : 720, encoder: "auto",
                                             short_subtitles: output.currentIndex !== 1 && captions.checked,
                                             short_pacing: output.currentIndex !== 1 && pacing.checked,
                                             censor_profanity: censor.checked,
                                             webcam_mode: output.currentIndex !== 1 && webcam.checked ? "auto" : "off",
                                             editorial_brief: analysis.currentIndex === 3 ? brief.text : ""}
                                    if (a !== null) p.range_start_seconds = a
                                    if (b !== null) p.range_end_seconds = b
                                    if (sourceMode.currentIndex === 0) {
                                        if (!vod.text.trim()) { validation.text = "Добавьте ссылку Twitch."; return }
                                        p.url = vod.text.trim()
                                    } else {
                                        if (!sourceSelect.currentValue) { validation.text = "Выберите видео из медиатеки."; return }
                                        p.source_id = sourceSelect.currentValue
                                    }
                                    backend.produce(p)
                                }
                            }
                        }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: win.panel; radius: 12; border.color: win.borderColor
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 20
                        spacing: 12
                        Heading { text: "Производство" }
                        Hint { Layout.fillWidth: true; text: "Новые задания и результаты действующего AI-движка." }
                        ListView {
                            Layout.fillWidth: true; Layout.fillHeight: true
                            clip: true; spacing: 8
                            model: backend.jobs
                            delegate: JobRow { width: ListView.view.width }
                        }
                    }
                }
            }
        }
        Rectangle {
            color: win.panel; radius: 12; border.color: win.borderColor
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 20; spacing: 12
                RowLayout {
                    Heading { text: "Медиатека" }
                    Item { Layout.fillWidth: true }
                    ActionButton { text: "Импорт видео"; primary: true; enabled: backend.connected && !backend.busy; onClicked: fileDialog.open() }
                }
                Hint { Layout.fillWidth: true; text: "Исходники и готовые результаты. Локальные файлы можно открыть в нативном плеере." }
                SplitView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Rectangle {
                        color: "#191c21"; radius: 8
                        SplitView.fillWidth: true
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 12
                            Label { text: "Исходники"; font.bold: true }
                            ListView {
                                Layout.fillWidth: true; Layout.fillHeight: true
                                model: backend.sources; clip: true; spacing: 6
                                delegate: Rectangle {
                                    required property var modelData
                                    width: ListView.view.width; height: 58; radius: 6; color: "#282d34"
                                    RowLayout {
                                        anchors.fill: parent; anchors.margins: 8
                                        Label { text: modelData.name || modelData.id; Layout.fillWidth: true; elide: Text.ElideRight }
                                        ActionButton {
                                            text: "Открыть"; enabled: !!modelData.local_path && modelData.kind !== "editor_image"
                                            onClicked: win.showPreview(modelData.id, modelData.name, false)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    Rectangle {
                        color: "#191c21"; radius: 8
                        SplitView.preferredWidth: 550; SplitView.minimumWidth: 300
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 12
                            Label { text: "Экспортированные видео"; font.bold: true }
                            ListView {
                                Layout.fillWidth: true; Layout.fillHeight: true
                                model: backend.exports; clip: true; spacing: 6
                                delegate: Rectangle {
                                    required property var modelData
                                    width: ListView.view.width; height: 58; radius: 6; color: "#282d34"
                                    RowLayout {
                                        anchors.fill: parent; anchors.margins: 8
                                        Label { text: modelData.name || modelData.title || modelData.path || modelData.id; Layout.fillWidth: true; elide: Text.ElideRight }
                                        ActionButton { text: "Смотреть"; onClicked: win.showPreview(modelData.id, modelData.name || modelData.title || modelData.id, true) }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        Rectangle {
            color: win.panel; radius: 12; border.color: win.borderColor
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 18; spacing: 10
                RowLayout {
                    Heading { text: win.previewTitle || "Монтажная · предпросмотр" }
                    Item { Layout.fillWidth: true }
                    ActionButton { text: "Выбрать материал"; onClicked: win.navigate(1) }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    color: "#101216"; radius: 8
                    VideoOutput { id: video; anchors.fill: parent; anchors.margins: 8; fillMode: VideoOutput.PreserveAspectFit }
                    Hint { anchors.centerIn: parent; visible: !win.previewId; text: "Откройте видео из медиатеки" }
                }
                RowLayout {
                    ActionButton { text: player.playbackState === MediaPlayer.PlayingState ? "Пауза" : "Воспроизвести"; enabled: !!win.previewId; onClicked: player.playbackState === MediaPlayer.PlayingState ? player.pause() : player.play() }
                    Label { text: win.timecode(player.position) }
                    Slider { Layout.fillWidth: true; from: 0; to: Math.max(1, player.duration); value: player.position; enabled: player.seekable; onMoved: player.position = value }
                    Label { text: win.timecode(player.duration) }
                    Slider { Layout.preferredWidth: 100; from: 0; to: 1; value: 0.8; onMoved: audio.volume = value }
                }
                Hint { Layout.fillWidth: true; color: "#e8b17b"; visible: player.error !== MediaPlayer.NoError; text: player.errorString }
                Hint { Layout.fillWidth: true; text: "Итерация 0.50.0 alpha 1: нативный плеер. Многодорожечный редактор, запись микрофона и обработка звука ещё не перенесены в Qt; исходный редактор 0.41.2 сохранён." }
            }
            MediaPlayer {
                id: player
                source: win.previewId ? backend.mediaUrl(win.previewId, win.previewExport) : ""
                videoOutput: video
                audioOutput: AudioOutput { id: audio; volume: 0.8 }
            }
        }
        Rectangle {
            color: win.panel; radius: 12; border.color: win.borderColor
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 20
                RowLayout {
                    Heading { text: "Очередь задач" }
                    Item { Layout.fillWidth: true }
                    ActionButton { text: "Обновить"; onClicked: backend.refresh() }
                }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 8; model: backend.jobs
                    delegate: JobRow { width: ListView.view.width }
                }
            }
        }
    }
    component JobRow: Rectangle {
        required property var modelData
        height: 86; radius: 8; color: "#292d34"
        RowLayout {
            anchors.fill: parent; anchors.margins: 12
            ColumnLayout {
                Layout.fillWidth: true; spacing: 6
                Label { text: modelData.kind + " · " + (modelData.status || ""); font.bold: true; Layout.fillWidth: true; elide: Text.ElideRight }
                Hint { text: modelData.error || modelData.message || modelData.id; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
            }
            ActionButton {
                text: "Отменить"
                visible: ["queued", "running"].indexOf(modelData.status) >= 0
                enabled: backend.connected && !backend.busy
                onClicked: backend.cancel(modelData.id)
            }
            ActionButton {
                text: "Повторить"
                visible: ["failed", "cancelled", "interrupted"].indexOf(modelData.status) >= 0
                enabled: backend.connected && !backend.busy
                onClicked: backend.retry(modelData.id)
            }
        }
    }
    footer: Rectangle {
        height: 34; color: "#1d2025"
        Hint { anchors.verticalCenter: parent.verticalCenter; anchors.left: parent.left; anchors.leftMargin: 18; text: backend.notice; width: parent.width - 36; elide: Text.ElideRight; wrapMode: Text.NoWrap }
    }
}
