package com.openmine

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

@Composable internal fun WorkspaceLoadout(records:List<StrictObject>,onProjects:()->Unit,onModels:()->Unit,onConnectors:()->Unit){
    val context=LocalContext.current
    val state by remember{AssistantSessionController.get(context)}.state.collectAsState()
    val session=state.session
    val project=WorkspaceNavigation.project(records,session.current.projectId)
    val revision by McpSessions.revision.collectAsState()
    var connectors by remember{mutableStateOf<List<McpConnection>>(emptyList())}
    var error by remember{mutableStateOf("")}
    LaunchedEffect(revision){try{connectors=withContext(Dispatchers.IO){McpConnections(File(context.filesDir,"mcp-connections.json")).load()}}catch(e:Exception){error=e.message.orEmpty()}}
    LazyColumn(Modifier.fillMaxSize().testTag("workspace-loadout"),contentPadding=PaddingValues(14.dp),verticalArrangement=Arrangement.spacedBy(12.dp)){
        item{Text("Workspace loadout",style=MaterialTheme.typography.headlineSmall);Text("Your actual selection for this conversation",style=MaterialTheme.typography.bodySmall)}
        item{Card(Modifier.fillMaxWidth()){Column(Modifier.padding(14.dp)){
            Text("AI MODEL",style=MaterialTheme.typography.labelMedium,color=MaterialTheme.colorScheme.primary)
            Text(session.model.ifBlank{"No model configured"},style=MaterialTheme.typography.titleMedium)
            Text("Configured model ID; a response or health check is needed to verify availability.",style=MaterialTheme.typography.bodySmall)
            TextButton(onModels){Text("Choose model / connection")}
        }}}
        item{Card(Modifier.fillMaxWidth()){Column(Modifier.padding(14.dp)){
            Text("CURRENT PROJECT",style=MaterialTheme.typography.labelMedium,color=MaterialTheme.colorScheme.primary)
            Text(project?.title ?: if(session.current.projectId==null)"No project selected" else "Selected project is unavailable",style=MaterialTheme.typography.titleMedium)
            Text(project?.fields?.get("OBJECT_SUMMARY")?.takeUnless{it=="NONE"} ?: "Choose a project to set the workspace brief.")
            project?.sections?.get("CONTENT")?.get("CONTENT_PURPOSE")?.takeUnless{it=="NONE"}?.let{Text("Goal: $it",style=MaterialTheme.typography.bodyMedium)}
            TextButton(onProjects){Text("Choose project")}
        }}}
        item{Text("MCP CONNECTORS",style=MaterialTheme.typography.labelLarge,color=MaterialTheme.colorScheme.primary)}
        val selected=connectors.filter{it.selected}
        if(selected.isEmpty())item{Text("No MCP servers selected. Saved reference records do not establish connections.")}
        items(selected,key={it.id}){config->ListItem(headlineContent={Text(config.name)},supportingContent={Text(if(McpSessions.get(config.id)!=null)"Selected - last handshake passed" else "Selected - reconnect required")})}
        item{TextButton(onConnectors){Text("Manage MCP connections")};if(error.isNotBlank())Text(error,color=MaterialTheme.colorScheme.error)}
        item{Text("ACTIVE SKILLS / SOURCES",style=MaterialTheme.typography.labelLarge,color=MaterialTheme.colorScheme.primary)
            val sources=records.filter{it.id in session.current.sourceIds}
            Text(sources.joinToString("\n"){it.title}.ifBlank{"No explicit sources selected"})
            Text("${session.current.excludedIds.size} exclusions - shared memory ${if(session.current.sharedMemory)"enabled" else "off"}",style=MaterialTheme.typography.bodySmall)
        }
    }
}
