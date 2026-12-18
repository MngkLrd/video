import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme
import "StudioStyle.js" as Style

Item {
    id:desk
    required property var workspace
    required property var timeline
    readonly property var recent:backend.sources.filter(s=>s.local_path&&s.duration>0&&s.kind!=="editor_audio").slice(0,3)
    readonly property bool light:backend.lightTheme
    readonly property color ink:Theme.color("text",light)
    readonly property color muted:Theme.color("muted",light)
    readonly property color accent:Theme.color("accent",light)
    ColumnLayout{
        anchors.centerIn:parent;width:Math.min(990,parent.width-74);spacing:15
        RowLayout{
            Layout.fillWidth:true
            StudioLabel{text:"Новый монтаж";font.pixelSize:30;font.weight:Font.DemiBold;Layout.fillWidth:true}
            StudioButton{objectName:"openExisting";text:"Открыть проект";glyph:"folder";enabled:backend.connected&&!backend.busy;onClicked:desk.timeline.openSaved()}
        }
        RowLayout{
            spacing:14;Layout.fillWidth:true
            Rectangle{
                Layout.fillWidth:true;Layout.preferredWidth:580;Layout.preferredHeight:desk.height>680?258:198
                radius:14;clip:true;border.color:hover.hovered?desk.accent:desk.light?"#cbc6f0":"#4d4772"
                gradient:Gradient{orientation:Gradient.Horizontal;GradientStop{position:0;color:desk.light?"#f0edff":"#272439"}GradientStop{position:1;color:desk.light?"#e2ddfb":"#332c50"}}
                HoverHandler{id:hover;cursorShape:Qt.PointingHandCursor}
                MouseArea{anchors.fill:parent;enabled:backend.connected&&!backend.busy;onClicked:desk.timeline.openImport()}
                Item{
                    anchors.right:parent.right;anchors.rightMargin:24;anchors.verticalCenter:parent.verticalCenter;width:126;height:110;visible:parent.width>500
                    Repeater{model:3;delegate:Rectangle{
                        required property int index
                        width:98;height:74;x:12+index*2;y:16+index*6;radius:9
                        rotation:(index-1)*(hover.hovered?20:13)-4
                        Behavior on rotation{NumberAnimation{duration:170;easing.type:Easing.OutCubic}}
                        color:["#8478e0","#b6acfd","#e3dfff"][index];border.color:"#80ffffff"
                        Image{visible:index===2;anchors.centerIn:parent;source:Style.iconUrl("play","#473b8a");width:33;height:33;sourceSize.width:66;sourceSize.height:66}
                    }}
                }
                ColumnLayout{
                    anchors.left:parent.left;anchors.leftMargin:26;anchors.verticalCenter:parent.verticalCenter;spacing:9
                    StudioLabel{text:"Перетащите видео сюда";font.pixelSize:21;font.weight:Font.DemiBold}
                    StudioLabel{text:backend.connected?"Или выберите файл на компьютере":"Подключаю движок…";color:desk.muted}
                    StudioButton{objectName:"openFirst";Layout.topMargin:10;implicitHeight:38;leftPadding:16;text:backend.busy?"Открываю…":"Открыть видео";primary:true;glyph:"plus";help:"Начать монтаж · Ctrl+O";enabled:backend.connected&&!backend.busy;onClicked:desk.timeline.openImport()}
                }
            }
            ColumnLayout{
                Layout.preferredWidth:312;Layout.minimumWidth:268;Layout.fillHeight:true;spacing:10
                Repeater{
                    model:[["wand","Автонарезка","Shorts и длинные видео"],["layers","Пакетная нарезка","Несколько фрагментов по времени"]]
                    delegate:Button{
                        id:mode
                        required property var modelData
                        required property int index
                        Layout.fillWidth:true;Layout.fillHeight:true
                        Accessible.name:modelData[1]
                        onClicked:if(index===0)desk.workspace.navigate(0);else desk.workspace.batchMode=true
                        background:Rectangle{color:Theme.color(mode.hovered?"raised":"panel",desk.light);radius:12;border.color:mode.visualFocus||mode.hovered?desk.accent:Theme.color("border",desk.light)}
                        contentItem:RowLayout{
                            spacing:12;anchors.fill:parent;anchors.margins:16
                            Image{source:Style.iconUrl(mode.modelData[0],desk.accent);sourceSize.width:44;sourceSize.height:44;Layout.preferredWidth:22;Layout.preferredHeight:22}
                            ColumnLayout{Layout.fillWidth:true;spacing:4
                                StudioLabel{text:mode.modelData[1];font.pixelSize:15;font.weight:Font.DemiBold}
                                StudioLabel{text:mode.modelData[2];color:desk.muted;font.pixelSize:12;Layout.fillWidth:true;wrapMode:Text.WordWrap}
                            }
                            Image{source:Style.iconUrl("right",desk.muted);sourceSize.width:30;sourceSize.height:30;Layout.preferredWidth:15;Layout.preferredHeight:15}
                        }
                    }
                }
            }
        }
        StudioLabel{visible:!!desk.timeline.message;text:desk.timeline.message;color:Theme.color("warning",desk.light);Layout.fillWidth:true;wrapMode:Text.WordWrap;maximumLineCount:2}
        RowLayout{Layout.topMargin:7
            StudioLabel{text:desk.recent.length?"Недавние материалы":"Быстрый старт";font.pixelSize:17;font.weight:Font.DemiBold;Layout.fillWidth:true}
            StudioButton{text:"Медиатека";glyph:"media";quiet:true;onClicked:desk.workspace.navigate(1)}
        }
        RowLayout{
            spacing:12;Layout.fillWidth:true
            Repeater{model:desk.recent.length?desk.recent:3
                delegate:Button{
                    id:recentCard
                    required property var modelData
                    required property int index
                    readonly property bool real:!!desk.recent.length
                    Layout.fillWidth:true;Layout.preferredWidth:1;Layout.preferredHeight:real?(desk.height>670?174:121):83
                    enabled:real&&backend.connected&&!backend.busy
                    Accessible.name:real?modelData.name:""
                    onClicked:desk.workspace.openLibrarySource(modelData)
                    padding:0
                    background:Rectangle{color:Theme.color(recentCard.hovered?"raised":"panel",desk.light);border.color:recentCard.hovered||recentCard.visualFocus?desk.accent:Theme.color("border",desk.light);radius:9}
                    contentItem:ColumnLayout{
                        spacing:0
                        Item{visible:recentCard.real;Layout.fillWidth:true;Layout.fillHeight:true;clip:true
                            Image{anchors.fill:parent;anchors.margins:4;visible:status===Image.Ready;source:desk.visible&&recentCard.real?backend.thumbnailUrlAt(recentCard.modelData.id,1):"";fillMode:Image.PreserveAspectCrop;asynchronous:true}
                            Rectangle{anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:10;color:"#c00c0e18";radius:4;width:clockLabel.implicitWidth+12;height:20
                                StudioLabel{id:clockLabel;anchors.centerIn:parent;text:recentCard.real?desk.workspace.sourceDuration(recentCard.modelData):"";font.pixelSize:11;color:"white"}}
                        }
                        RowLayout{
                            Layout.margins:10;Layout.fillWidth:true
                            StudioLabel{visible:!recentCard.real;text:"0"+(recentCard.index+1);color:desk.accent;font.weight:Font.DemiBold}
                            StudioLabel{Layout.fillWidth:true;elide:Text.ElideRight;maximumLineCount:recentCard.real?1:2;wrapMode:Text.WordWrap;text:recentCard.real?recentCard.modelData.name:["Откройте видео или перетащите файл","Выделите лишнее на линейке времени","Нажмите «Убрать» и экспортируйте"][recentCard.index]}
                        }
                    }
                }
            }
            Item{visible:desk.recent.length===1||desk.recent.length===2;Layout.fillWidth:true;Layout.preferredWidth:desk.recent.length===1?2:1}
        }
    }
}
