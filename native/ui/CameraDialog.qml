import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

StudioDialog {
    id: root
    objectName: "productionCamera"
    title: "Выбор области веб-камеры"
    width: Math.min(900, parent ? parent.width - 40 : 900)
    standardButtons: Dialog.Ok | Dialog.Cancel

    required property string requestOwner
    property int requestSerial: 0
    property bool dialogOpened: false
    property string key: ""
    property string token: ""
    property string postRequestToken: ""
    property string statusRequestToken: ""
    property string jobId: ""
    property bool loading: false
    property bool reading: false
    property bool requestPending: false
    property bool requestSent: false
    property bool requestInFlight: false
    property bool syncingFields: false
    property bool fieldsDirty: false
    property string status: ""
    property var crop: null
    property var previewCrop: null
    property var suggestedCrop: null
    property var requestSource: ({})
    property string requestHint: "auto"
    property real frameSeconds: 0
    property string imageData: ""

    signal cropConfirmed(string key, var crop)

    function valid(c) {
        return c && [c.x, c.y, c.w, c.h].every(Number.isFinite)
            && c.x >= 0 && c.y >= 0 && c.w >= .02 && c.h >= .02
            && c.x + c.w <= 1.000001 && c.y + c.h <= 1.000001
    }

    function fieldsCrop() {
        let fields = [cropX, cropY, cropW, cropH]
        if (!fields.every(f => f.acceptableInput && f.text.trim().length > 0))
            return null
        let next = {
            x: Number(cropX.text) / 100,
            y: Number(cropY.text) / 100,
            w: Number(cropW.text) / 100,
            h: Number(cropH.text) / 100
        }
        return valid(next) ? next : null
    }

    function updateAcceptState() {
        if (!visible)
            return
        standardButton(Dialog.Ok).enabled = !loading && image.status === Image.Ready
            && (fieldsDirty ? !!fieldsCrop() : valid(crop))
    }

    function syncCropFields() {
        syncingFields = true
        if (valid(crop)) {
            cropX.text = (crop.x * 100).toFixed(2)
            cropY.text = (crop.y * 100).toFixed(2)
            cropW.text = (crop.w * 100).toFixed(2)
            cropH.text = (crop.h * 100).toFixed(2)
        } else {
            cropX.text = ""
            cropY.text = ""
            cropW.text = ""
            cropH.text = ""
        }
        fieldsDirty = false
        syncingFields = false
        updateAcceptState()
    }

    function updateCropFromFields() {
        if (syncingFields)
            return
        fieldsDirty = true
        let next = fieldsCrop()
        if (next) {
            crop = next
            previewCrop = Object.assign({}, next)
        } else {
            crop = null
            previewCrop = null
        }
        updateAcceptState()
    }

    function applyCropFields() {
        if (!fieldsDirty)
            return valid(crop)
        let next = fieldsCrop()
        if (!next) {
            status = "Проверьте координаты: рамка должна находиться внутри кадра и быть не меньше 2%."
            updateAcceptState()
            return false
        }
        crop = next
        previewCrop = Object.assign({}, next)
        fieldsDirty = false
        syncCropFields()
        return true
    }

    function requestFrame() {
        if (!dialogOpened || !token || !requestPending || requestSent || requestInFlight)
            return
        requestPending = false
        requestSent = true
        requestInFlight = true
        postRequestToken = token
        status = "Запрашиваем кадр…"
        backend.requestCamera(Object.assign({}, requestSource, {
            start_seconds: frameSeconds,
            webcam_hint: requestHint
        }), token)
    }

    function start(k, source, at, hint, old) {
        if (loading || jobId)
            return
        pollTimer.stop()
        requestSerial += 1
        key = k
        token = requestOwner + ":" + String(requestSerial) + ":" + Date.now().toString() + ":" + k
        jobId = ""
        loading = true
        reading = false
        requestPending = true
        requestSent = false
        statusRequestToken = ""
        crop = valid(old) ? Object.assign({}, old) : null
        previewCrop = valid(old) ? Object.assign({}, old) : null
        suggestedCrop = null
        imageData = ""
        requestSource = Object.assign({}, source || {})
        requestHint = hint || "auto"
        frameSeconds = Math.max(0, Math.min(604788, Number(at) || 0))
        frameAt.text = String(frameSeconds)
        status = "Подготавливаем предпросмотр…"
        syncCropFields()
        if (dialogOpened)
            requestFrame()
        else if (!visible)
            open()
    }

    function pollJob() {
        if (!dialogOpened || !jobId || reading || !token || statusRequestToken === token)
            return
        statusRequestToken = token
        backend.cameraStatus(jobId, token)
    }

    function clamp(v) {
        return Math.max(0, Math.min(1, v))
    }

    onOpened: {
        dialogOpened = true
        standardButton(Dialog.Ok).enabled = false
        Qt.callLater(function() { root.requestFrame() })
    }

    onClosed: {
        dialogOpened = false
        pollTimer.stop()
        if (jobId && loading && !reading)
            backend.cancelCamera(jobId)
        requestPending = false
        requestSent = false
        token = ""
        jobId = ""
        loading = false
        reading = false
        statusRequestToken = ""
    }

    onAccepted: {
        if (applyCropFields() && valid(crop) && image.status === Image.Ready)
            cropConfirmed(key, Object.assign({}, crop))
    }

    onCropChanged: {
        if (!fieldsDirty)
            syncCropFields()
        if (!valid(crop))
            previewCrop = null
    }

    onLoadingChanged: updateAcceptState()

    Timer {
        id: pollTimer
        interval: 1100
        repeat: true
        onTriggered: root.pollJob()
    }

    Connections {
        target: backend

        function onCameraQueued(t, id) {
            // Ignore queue notifications owned by another camera dialog.
            if (!root.postRequestToken || t !== root.postRequestToken)
                return
            root.requestInFlight = false
            root.postRequestToken = ""
            if (t !== root.token || !root.dialogOpened) {
                backend.cancelCamera(id)
                if (root.dialogOpened && root.requestPending)
                    Qt.callLater(function() { root.requestFrame() })
                return
            }
            root.jobId = id
            root.requestSent = false
            root.statusRequestToken = ""
            root.status = "Предпросмотр поставлен в очередь."
            pollTimer.start()
            Qt.callLater(function() { root.pollJob() })
        }

        function onCameraStatusReady(t, id, job) {
            if (t === root.statusRequestToken)
                root.statusRequestToken = ""
            if (t !== root.token || id !== root.jobId || !root.dialogOpened)
                return
            let state = String(job.status || "")
            let progress = Math.max(0, Math.min(100, Number(job.progress) || 0))
            root.status = (job.message || (state === "queued" ? "В очереди" : "Поиск веб-камеры")) + " · " + progress + "%"
            if (state === "queued" || state === "running")
                return

            pollTimer.stop()
            if (state === "completed") {
                root.reading = true
                root.status = "Задача завершена. Загружаю кадр…"
                backend.cameraResult(id, t)
                return
            }

            root.loading = false
            root.requestSent = false
            root.jobId = ""
            root.status = state === "cancelled"
                ? "Предпросмотр отменён. Нажмите «Другой кадр», чтобы повторить."
                : job.error || job.message || "Не удалось получить кадр."
        }

        function onCameraStatusFailed(t, id, error) {
            if (t === root.statusRequestToken)
                root.statusRequestToken = ""
            if (t !== root.token || id !== root.jobId || !root.dialogOpened)
                return
            pollTimer.stop()
            root.loading = false
            root.requestSent = false
            root.jobId = ""
            root.reading = false
            root.status = error
        }

        function onCameraReady(t, result) {
            if (t !== root.token || !root.dialogOpened)
                return
            pollTimer.stop()
            root.loading = false
            root.jobId = ""
            root.reading = false
            root.requestSent = false
            root.statusRequestToken = ""

            if (!result.preview_image) {
                root.imageData = ""
                root.crop = null
                root.previewCrop = null
                root.status = "Не удалось получить кадр для предпросмотра."
                return
            }

            root.imageData = "data:image/jpeg;base64," + result.preview_image
            root.suggestedCrop = result.suggested_webcam_crop || null
            let pinned = root.valid(root.crop)
            if (!pinned)
                root.crop = root.valid(root.suggestedCrop) ? Object.assign({}, root.suggestedCrop) : null
            root.previewCrop = root.valid(root.crop) ? Object.assign({}, root.crop) : null
            root.syncCropFields()

            if (pinned)
                root.status = "Закреплённая область сохранена. Проверьте её на новом кадре."
            else if (root.valid(root.suggestedCrop) && root.suggestedCrop.confidence === "ambiguous")
                root.status = "Есть несколько похожих лиц. Проверьте и выделите правильную вебку."
            else if (root.valid(root.suggestedCrop))
                root.status = "Найдена рамка. Проверьте, что в ней только вебка."
            else
                root.status = "Не удалось подтвердить границы. Выделите вебку на кадре мышью."
        }

        function onCameraFailed(t, error) {
            if (t === root.postRequestToken) {
                root.requestInFlight = false
                root.postRequestToken = ""
            }
            if (t !== root.token || !root.dialogOpened) {
                if (root.dialogOpened && root.requestPending)
                    Qt.callLater(function() { root.requestFrame() })
                return
            }
            pollTimer.stop()
            root.loading = false
            root.jobId = ""
            root.reading = false
            root.requestSent = false
            root.status = error
        }
    }

    ColumnLayout {
        width: parent.width
        spacing: 9

        RowLayout {
            Layout.fillWidth: true
            StudioLabel {
                Layout.fillWidth: true
                text: root.status
                wrapMode: Text.WordWrap
            }
            BusyIndicator {
                running: root.loading
                visible: running
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
            }
        }

        RowLayout {
            Layout.fillWidth: true
            StudioLabel { text: "Кадр, сек." }
            StudioField {
                id: frameAt
                Layout.preferredWidth: 110
                validator: DoubleValidator { bottom: 0; top: 604788; decimals: 3; locale: "C" }
                help: "Секунда исходного видео, из которой нужно взять кадр."
            }
            StudioButton {
                text: "Другой кадр"
                glyph: "refresh"
                help: "Загрузить другой кадр исходника для ручного выделения веб-камеры."
                enabled: !root.loading && frameAt.acceptableInput && frameAt.text.trim().length > 0
                onClicked: {
                    if (root.fieldsDirty && !root.applyCropFields())
                        return
                    root.start(root.key, root.requestSource, Number(frameAt.text), root.requestHint, root.crop)
                }
            }
            StudioButton {
                text: "Авторамка"
                glyph: "wand"
                help: "Подставить рамку, предложенную автоматическим анализатором."
                enabled: !root.loading && root.valid(root.suggestedCrop)
                onClicked: {
                    root.crop = Object.assign({}, root.suggestedCrop)
                    root.previewCrop = Object.assign({}, root.suggestedCrop)
                }
            }
            StudioButton {
                text: "Сбросить"
                help: "Убрать ручную рамку и вернуться к автоматическому поиску."
                enabled: !root.loading && root.valid(root.crop)
                onClicked: {
                    root.crop = null
                    root.previewCrop = null
                }
            }
            Item { Layout.fillWidth: true }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 360
            color: Theme.color("window", backend.lightTheme)
            radius: 8
            border.color: Theme.color("border", backend.lightTheme)
            clip: true

            Image {
                id: image
                anchors.fill: parent
                anchors.margins: 5
                source: root.imageData
                fillMode: Image.PreserveAspectFit
                cache: false
                asynchronous: true
                retainWhileLoading: true
                onStatusChanged: root.updateAcceptState()

                Rectangle {
                    visible: root.valid(root.crop) && image.status === Image.Ready
                    x: root.valid(root.crop) ? (image.width - image.paintedWidth) / 2 + root.crop.x * image.paintedWidth : 0
                    y: root.valid(root.crop) ? (image.height - image.paintedHeight) / 2 + root.crop.y * image.paintedHeight : 0
                    width: root.valid(root.crop) ? root.crop.w * image.paintedWidth : 0
                    height: root.valid(root.crop) ? root.crop.h * image.paintedHeight : 0
                    color: "#3383b6ff"
                    border.width: 2
                    border.color: Theme.color("accent", backend.lightTheme)
                }

                MouseArea {
                    anchors.fill: parent
                    enabled: image.status === Image.Ready && !root.loading
                    cursorShape: Qt.CrossCursor
                    property real sx: 0
                    property real sy: 0
                    property var previous: null

                    function nx(v) {
                        return root.clamp((v - (image.width - image.paintedWidth) / 2) / Math.max(1, image.paintedWidth))
                    }
                    function ny(v) {
                        return root.clamp((v - (image.height - image.paintedHeight) / 2) / Math.max(1, image.paintedHeight))
                    }

                    onPressed: m => {
                        previous = root.valid(root.crop) ? Object.assign({}, root.crop) : null
                        sx = nx(m.x)
                        sy = ny(m.y)
                    }
                    onPositionChanged: m => {
                        if (pressed) {
                            let x = nx(m.x)
                            let y = ny(m.y)
                            root.crop = {
                                x: Math.min(sx, x),
                                y: Math.min(sy, y),
                                w: Math.abs(x - sx),
                                h: Math.abs(y - sy)
                            }
                        }
                    }
                    onReleased: m => {
                        let x = nx(m.x)
                        let y = ny(m.y)
                        if (Math.abs(x - sx) >= .02 && Math.abs(y - sy) >= .02) {
                            root.crop = {
                                x: Math.min(sx, x),
                                y: Math.min(sy, y),
                                w: Math.abs(x - sx),
                                h: Math.abs(y - sy)
                            }
                            root.previewCrop = Object.assign({}, root.crop)
                        } else {
                            root.crop = previous
                            root.previewCrop = root.valid(previous) ? Object.assign({}, previous) : null
                        }
                    }
                    onCanceled: {
                        root.crop = previous
                        root.previewCrop = root.valid(previous) ? Object.assign({}, previous) : null
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            GridLayout {
                Layout.fillWidth: true
                columns: 4
                columnSpacing: 7
                rowSpacing: 5

                StudioLabel { text: "X, %" }
                StudioField {
                    id: cropX
                    Layout.preferredWidth: 72
                    placeholderText: "0.00"
                    validator: DoubleValidator { bottom: 0; top: 100; decimals: 2; locale: "C" }
                    onTextChanged: root.updateCropFromFields()
                    onEditingFinished: root.applyCropFields()
                }
                StudioLabel { text: "Y, %" }
                StudioField {
                    id: cropY
                    Layout.preferredWidth: 72
                    placeholderText: "0.00"
                    validator: DoubleValidator { bottom: 0; top: 100; decimals: 2; locale: "C" }
                    onTextChanged: root.updateCropFromFields()
                    onEditingFinished: root.applyCropFields()
                }
                StudioLabel { text: "Ш, %" }
                StudioField {
                    id: cropW
                    Layout.preferredWidth: 72
                    placeholderText: "0.00"
                    validator: DoubleValidator { bottom: 0; top: 100; decimals: 2; locale: "C" }
                    onTextChanged: root.updateCropFromFields()
                    onEditingFinished: root.applyCropFields()
                }
                StudioLabel { text: "В, %" }
                StudioField {
                    id: cropH
                    Layout.preferredWidth: 72
                    placeholderText: "0.00"
                    validator: DoubleValidator { bottom: 0; top: 100; decimals: 2; locale: "C" }
                    onTextChanged: root.updateCropFromFields()
                    onEditingFinished: root.applyCropFields()
                }
            }

            Rectangle {
                id: cropPreviewPanel
                visible: root.valid(root.previewCrop) && image.status === Image.Ready
                Layout.preferredWidth: 190
                Layout.preferredHeight: 112
                radius: 8
                color: Theme.color("window", backend.lightTheme)
                border.color: Theme.color("border", backend.lightTheme)
                clip: true

                Image {
                    anchors.fill: parent
                    anchors.margins: 5
                    source: root.imageData
                    asynchronous: true
                    cache: true
                    fillMode: Image.PreserveAspectFit
                    sourceSize: Qt.size(Math.max(1, image.implicitWidth), Math.max(1, image.implicitHeight))
                    sourceClipRect: root.valid(root.previewCrop) && image.implicitWidth > 0 && image.implicitHeight > 0
                        ? Qt.rect(
                            root.previewCrop.x * image.implicitWidth,
                            root.previewCrop.y * image.implicitHeight,
                            Math.max(1, Math.min(image.implicitWidth - root.previewCrop.x * image.implicitWidth, root.previewCrop.w * image.implicitWidth)),
                            Math.max(1, Math.min(image.implicitHeight - root.previewCrop.y * image.implicitHeight, root.previewCrop.h * image.implicitHeight))
                        )
                        : Qt.rect(0, 0, Math.max(1, image.implicitWidth), Math.max(1, image.implicitHeight))
                }
            }
        }

        StudioLabel {
            Layout.fillWidth: true
            color: Theme.color("muted", backend.lightTheme)
            text: root.valid(root.crop) && image.status === Image.Ready
                ? "Область: X " + (root.crop.x * 100).toFixed(2) + "% · Y " + (root.crop.y * 100).toFixed(2)
                    + "% · " + (root.crop.w * 100).toFixed(2) + "% × " + (root.crop.h * 100).toFixed(2)
                    + "% · пропорции " + (root.crop.w * image.implicitWidth / Math.max(1, root.crop.h * image.implicitHeight)).toFixed(2) + ":1"
                : "Выделите прямоугольник мышью или задайте X, Y, ширину и высоту вручную."
        }
    }
}
