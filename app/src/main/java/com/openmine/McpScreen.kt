package com.openmine

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.File

@Composable internal fun McpScreen(onLegacyRecords:()->Unit){
    val context=LocalContext.current
    val store=remember{McpConnections(File(context.filesDir,"mcp-connections.json"))}
    val scope=rememberCoroutineScope()
    val revision by McpSessions.revision.collectAsState()
    var configs by remember{mutableStateOf<List<McpConnection>>(emptyList())}
    var error by remember{mutableStateOf("")};var loaded by remember{mutableStateOf(false)}
    var name by remember{mutableStateOf("")};var endpoint by remember{mutableStateOf("")};var token by remember{mutableStateOf("")}
    var busy by remember{mutableStateOf(false)};var output by remember{mutableStateOf("")}
    var control by remember{mutableStateOf<ModelRequestControl?>(null)}
    var selectedTool by remember{mutableStateOf<Pair<String,McpTool>?>(null)}
    var arguments by remember{mutableStateOf("{}")};var review by remember{mutableStateOf<JSONObject?>(null)}
    var connecting by remember{mutableStateOf<McpConnection?>(null)}
    var pendingDelete by remember{mutableStateOf<McpConnection?>(null)}
    LaunchedEffect(Unit){try{configs=withContext(Dispatchers.IO){store.load()};loaded=true}catch(e:Exception){error="Cannot load MCP configuration: ${e.message}. Original file preserved."}}
    DisposableEffect(Unit){onDispose{control?.cancelRequest()}}
    fun perform(action:suspend(ModelRequestControl)->String){
        if(busy)return
        val request=ModelRequestControl(60000);control=request;busy=true;error=""
        scope.launch{try{output=action(request)}catch(e:CancellationException){throw e}catch(e:Exception){error=if(request.reason!=null)"MCP operation cancelled or exceeded 60 seconds; the remote action may still finish." else e.message.orEmpty()}finally{request.close();control=null;busy=false}}
    }
    fun save(next:List<McpConnection>)=perform{withContext(Dispatchers.IO){store.save(next)};configs=next;"Connection settings saved. No server action ran."}
    connecting?.let{config->AlertDialog(onDismissRequest={connecting=null;token=""},title={Text("Connect to ${config.name}")},text={Column{
        Text("Connects to the saved MCP endpoint and reads its advertised tools. Token stays in this app process only; it is never saved in backups.")
        OutlinedTextField(token,{token=it},label={Text("Bearer token (without Bearer prefix)")},visualTransformation=PasswordVisualTransformation(),modifier=Modifier.fillMaxWidth())
    }},confirmButton={TextButton({val secret=token.trim();token="";connecting=null;perform{request->
        val client=McpClient(config.endpoint,secret)
        val tools=withContext(Dispatchers.IO){client.connect(request)}
        McpSessions.put(config.id,client);"${config.name}: handshake passed; ${tools.size} tools advertised."
    }}){Text("CONNECT + LIST TOOLS")}},dismissButton={TextButton({connecting=null;token=""}){Text("CANCEL")}})}
    review?.let{args->val selected=selectedTool;AlertDialog(onDismissRequest={review=null},title={Text("Run MCP tool?")},text={SelectionContainer{Text("${configs.firstOrNull{it.id==selected?.first}?.name}: ${selected?.second?.name}\n\n${args.toString(2)}\n\nThis sends these exact arguments to the server. It may read or modify remote data. Cancelling the wait does not undo a remote action.")}},confirmButton={TextButton({review=null;if(selected!=null)perform{request->
        val client=McpSessions.get(selected.first) ?: error("Reconnect before running tools")
        val result=withContext(Dispatchers.IO){client.call(selected.second.name,args,request)}
        result.toString(2)
    }}){Text("RUN EXACT REQUEST")}},dismissButton={TextButton({review=null}){Text("CANCEL")}})}
    pendingDelete?.let{config->AlertDialog(onDismissRequest={pendingDelete=null},title={Text("Remove ${config.name}?")},text={Text("Removes this app's server configuration and selection. Remote data is unchanged.")},confirmButton={TextButton({pendingDelete=null;McpSessions.disconnect(config.id);save(configs.filterNot{it.id==config.id})}){Text("REMOVE")}},dismissButton={TextButton({pendingDelete=null}){Text("CANCEL")}})}
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(12.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){
        item{Text("MCP connections",style=MaterialTheme.typography.titleLarge);Text("Connect a Streamable HTTP MCP server for GitHub, Drive, Lovable or another service. Supply its actual server URL and authorized token. OAuth sign-in, stdio servers and automatic chat dispatch are not supported here; tools run only after review.",style=MaterialTheme.typography.bodySmall)}
        item{OutlinedTextField(name,{name=it},Modifier.fillMaxWidth(),label={Text("Connection name")},enabled=!busy && loaded);OutlinedTextField(endpoint,{endpoint=it},Modifier.fillMaxWidth(),label={Text("MCP server URL")},placeholder={Text("https://your-server/mcp")},enabled=!busy && loaded)}
        item{Button({runCatching{store.create(name,endpoint)}.onSuccess{config->save(configs+config);name="";endpoint=""}.onFailure{error=it.message.orEmpty()}},enabled=loaded && !busy && name.isNotBlank() && endpoint.isNotBlank()){Text("Save server")}}
        items(configs,key={it.id}){config->
            val client=remember(config.id,revision){McpSessions.get(config.id)}
            Card(Modifier.fillMaxWidth()){Column(Modifier.padding(12.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
                Text(config.name,style=MaterialTheme.typography.titleMedium);Text(if(client!=null)"Connected - last handshake passed" else "Configured - not connected",style=MaterialTheme.typography.bodySmall)
                Text(McpClient.endpointUri(config.endpoint).host,style=MaterialTheme.typography.bodySmall)
                Row{Checkbox(config.selected,{value->save(configs.map{if(it.id==config.id)it.copy(selected=value)else it})},enabled=!busy);Text("Include in workspace loadout",Modifier.padding(top=12.dp))}
                OutlinedButton({connecting=config},enabled=!busy){Text(if(client==null)"Connect" else "Reconnect")}
                if(client!=null){TextButton({McpSessions.disconnect(config.id);selectedTool=null},enabled=!busy){Text("Disconnect locally")}
                    client.tools.forEach{tool->TextButton({selectedTool=config.id to tool;arguments="{}"},enabled=!busy){Text(tool.name)}}
                }
                TextButton({pendingDelete=config},enabled=!busy){Text("Remove server")}
            }}
        }
        selectedTool?.let{selection->item{
            Text(selection.second.name,style=MaterialTheme.typography.titleMedium);Text(selection.second.description)
            SelectionContainer{Text(selection.second.schema.toString(2).take(12000),style=MaterialTheme.typography.bodySmall)}
            OutlinedTextField(arguments,{if(it.length<=8192)arguments=it},Modifier.fillMaxWidth(),label={Text("Exact arguments (JSON object)")},enabled=!busy)
            Button({runCatching{JSONObject(arguments)}.onSuccess{review=it}.onFailure{error="Arguments must be a JSON object"}},enabled=!busy){Text("Review tool request")}
        }}
        if(busy)item{LinearProgressIndicator(Modifier.fillMaxWidth());OutlinedButton({control?.cancelRequest()}){Text("Cancel wait")}}
        if(error.isNotBlank())item{Text(error,color=MaterialTheme.colorScheme.error)}
        if(output.isNotBlank())item{SelectionContainer{Text(output.take(32000))};if(output.length>32000)Text("Display limited to 32,000 characters.")}
        item{TextButton(onLegacyRecords){Text("Saved connector reference records")}}
    }
}
