package com.openmine

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable internal fun WorkspaceFrame(screen:Int,route:String,project:String?,onNavigate:(Int)->Unit,onAction:(String)->Unit,content:@Composable BoxScope.()->Unit){
    var menu by remember{mutableStateOf(false)}
    var focus by rememberSaveable{mutableStateOf(false)}
    val names=mapOf(0 to "Models",1 to "Projects",2 to "MCP",3 to "Knowledge",4 to "Skills",6 to "Tools",8 to "Browser",9 to "Terminal",10 to "Diagnostics")
    val icons=mapOf(0 to Icons.Outlined.Memory,1 to Icons.Outlined.FolderOpen,2 to Icons.Outlined.Hub,3 to Icons.Outlined.LibraryBooks,4 to Icons.Outlined.Build,6 to Icons.Outlined.Construction,8 to Icons.Outlined.Language,9 to Icons.Outlined.Terminal,10 to Icons.Outlined.MonitorHeart)
    Column(Modifier.fillMaxSize().testTag("hud-root")){
        Row(Modifier.fillMaxWidth().heightIn(min=56.dp).padding(horizontal=12.dp),verticalAlignment=Alignment.CenterVertically){
            Icon(Icons.Outlined.Widgets,null,tint=MaterialTheme.colorScheme.primary,modifier=Modifier.size(26.dp))
            Column(Modifier.weight(1f).padding(start=10.dp)){
                Text("Open Mine",style=MaterialTheme.typography.titleMedium)
                Text(project ?: "Choose a project",fontSize=11.sp,color=MaterialTheme.colorScheme.onSurfaceVariant,maxLines=1,overflow=TextOverflow.Ellipsis)
            }
            Box{
                IconButton({menu=true},Modifier.size(48.dp).testTag("workspace-actions")){Icon(Icons.Outlined.MoreVert,"Settings menu")}
                DropdownMenu(menu,{menu=false}){
                    DropdownMenuItem(text={Text("Settings")},onClick={menu=false;onNavigate(11)})
                    DropdownMenuItem(text={Text(if(focus)"Show work rail" else "Focus workspace")},onClick={menu=false;focus=!focus})
                    HorizontalDivider()
                    DropdownMenuItem(text={Text("Open Mine ${BuildConfig.VERSION_NAME}")},onClick={},enabled=false)
                }
            }
        }
        HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant.copy(alpha=.35f))
        Row(Modifier.weight(1f)){
            if(!focus)Column(Modifier.width(82.dp).fillMaxHeight().verticalScroll(rememberScrollState()).padding(4.dp),verticalArrangement=Arrangement.spacedBy(4.dp)){
                WorkspaceNavigation.workAreas.forEach{id->
                    val active=screen==id && route.isBlank()
                    Column(Modifier.fillMaxWidth().heightIn(min=58.dp).clip(RoundedCornerShape(12.dp))
                        .background(if(active)MaterialTheme.colorScheme.primary.copy(alpha=.16f)else Color.Transparent)
                        .clickable(role=Role.Tab){onNavigate(id)}.semantics{selected=active}.testTag("nav-$id").padding(vertical=8.dp),horizontalAlignment=Alignment.CenterHorizontally){
                        Icon(icons.getValue(id),null,tint=if(active)MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.size(21.dp))
                        Text(names.getValue(id),fontSize=10.sp,maxLines=1,modifier=Modifier.padding(top=4.dp))
                    }
                }
            }
            Box(Modifier.weight(1f).fillMaxHeight(),content=content)
        }
        HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant.copy(alpha=.35f))
        Row(Modifier.fillMaxWidth().background(Color(0xFF091528)).padding(horizontal=4.dp,vertical=4.dp)){
            val labels=listOf("AI chat","Current project","Files","Loadout")
            val actionIcons=listOf(Icons.Outlined.Chat,Icons.Outlined.FolderOpen,Icons.Outlined.ImportExport,Icons.Outlined.DashboardCustomize)
            WorkspaceNavigation.bottomActions.forEachIndexed{i,action->
                val selected=if(action=="chat")screen==12 && route.isBlank() else route==action
                Column(Modifier.weight(1f).heightIn(min=64.dp).clip(RoundedCornerShape(14.dp))
                    .background(if(selected)MaterialTheme.colorScheme.primary.copy(alpha=.14f)else Color.Transparent)
                    .clickable(role=Role.Tab){onAction(action)}.semantics{this.selected=selected}.testTag("action-$action").padding(vertical=7.dp),horizontalAlignment=Alignment.CenterHorizontally){
                    Icon(actionIcons[i],null,tint=if(selected)MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,modifier=Modifier.size(22.dp))
                    Text(labels[i],fontSize=10.sp,maxLines=2,modifier=Modifier.padding(top=4.dp))
                }
            }
        }
    }
}
