package com.openmine

import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*

@Composable
fun OperationalModelPanel(c:Context,busy:Boolean) {
    val scope=rememberCoroutineScope()
    var config by remember { mutableStateOf(OperationalModel.load(c)) }
    var status by remember { mutableStateOf("") }
    var testing by remember { mutableStateOf(false) }
    Text("Local tool dispatcher",style=MaterialTheme.typography.titleMedium)
    Text("Separate on-device model server: "+OperationalModel.ENDPOINT+
        ". Enable after starting a compatible tool-capable GGUF model. This setting does not install or start a model. "+
        "Direct tool requests can avoid the primary provider; other requests can delegate without native primary tool calling. All calls still require review.")
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
        Text("Use local tool dispatcher",modifier=Modifier.weight(1f))
        Switch(config.enabled,{config=config.copy(enabled=it)},enabled=!busy&&!testing)
    }
    OutlinedTextField(config.model,{config=config.copy(model=it)},label={Text("Local tool model ID")},
        enabled=!busy&&!testing,singleLine=true,modifier=Modifier.fillMaxWidth())
    Row {
        TextButton({
            try{OperationalModel.save(c,config);status="Dispatcher settings saved."}
            catch(e:Exception){status=e.message ?: "Could not save dispatcher settings."}
        },enabled=!busy&&!testing){Text("Save dispatcher settings")}
        TextButton({
            scope.launch{
                testing=true
                val control=ModelRequestControl(18000)
                try{
                    val ids=withContext(Dispatchers.IO){ModelApi.models(OperationalModel.ENDPOINT,"",control)}
                    status=if(config.model in ids)"Local server reports the configured model. Tool calling still requires testing."
                    else "Model ID not found. Available: "+ids.joinToString(", ")
                }catch(e:CancellationException){control.cancelRequest();throw e}
                catch(e:Exception){status="Local server unavailable or incompatible."}
                finally{control.close();testing=false}
            }
        },enabled=!busy&&!testing){Text("Test local server")}
    }
    if(status.isNotBlank())Text(status)
}
