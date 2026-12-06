import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "StudioTheme.js" as Theme

StudioDialog {
    id:root
    title:"План AI-нарезки";modal:true;standardButtons:Dialog.Close
    width:Math.min(800,parent?parent.width-50:800)
    height:Math.min(620,parent?parent.height-50:620)
    property string jobId:""
    property var planData:({})
    property string status:""
    function showPlan(id){jobId=id;planData={};status="Загрузка плана…";open();backend.requestProductionPlan(id)}
    Connections{
        target:backend
        function onProductionPlanReady(id,plan,error){if(id!==root.jobId)return;root.planData=plan;root.status=error||("Кандидатов: "+(plan.candidate_count||0))}
    }
    ColumnLayout{
        anchors.fill:parent;spacing:8
        StudioLabel{text:root.status;Layout.fillWidth:true;wrapMode:Text.WordWrap}
        StudioLabel{text:"План: "+Math.round(root.planData.long_seconds||0)+" с длинного видео · "+(root.planData.shorts||[]).length+" Shorts";color:(Theme.color("muted",backend.lightTheme))}
        ListView {
            Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:5
            model:(root.planData.long||[]).map(x=>Object.assign({format:"16:9"},x)).concat((root.planData.shorts||[]).map(x=>Object.assign({format:"9:16"},x)))
            delegate:Rectangle {
                required property var modelData
                width:ListView.view.width;height:80;color:(Theme.color("raised",backend.lightTheme));radius:6
                ColumnLayout{
                    anchors.fill:parent;anchors.margins:8
                    StudioLabel{text:modelData.format+" · "+(modelData.title||"Эпизод")+" · "+Math.round(modelData.score||0);font.bold:true;Layout.fillWidth:true;elide:Text.ElideRight}
                    StudioLabel{text:Math.round(modelData.start||0)+"–"+Math.round(modelData.end||0)+" с · "+(modelData.parts||[]).length+" частей";color:(Theme.color("muted",backend.lightTheme))}
                    StudioLabel{text:modelData.reason||"";Layout.fillWidth:true;elide:Text.ElideRight}
                }
            }
        }
        StudioLabel{text:(root.planData.warnings||[]).join(" · ");visible:text.length>0;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:(Theme.color("warning",backend.lightTheme))}
    }
}
