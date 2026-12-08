package com.openmine

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.util.UUID
import kotlinx.coroutines.flow.MutableStateFlow

internal data class McpConnection(val id:String,val name:String,val endpoint:String,val selected:Boolean=false)
internal class McpConnections(private val file:File){
    @Synchronized fun load():List<McpConnection>{
        if(!file.exists())return emptyList()
        require(file.length()<=256*1024){"MCP configuration exceeds limit"}
        val root=JSONObject(file.readText());require(root.getInt("schema")==1){"Unsupported MCP configuration"}
        val list=root.getJSONArray("connections");require(list.length()<=32){"Too many MCP connections"}
        return (0 until list.length()).map{index->val item=list.getJSONObject(index)
            McpConnection(item.getString("id"),item.getString("name"),item.getString("endpoint"),item.optBoolean("selected"))
        }.also{validate(it)}
    }
    private fun validate(connections:List<McpConnection>){
        require(connections.size<=32 && connections.map{it.id}.distinct().size==connections.size){"Invalid MCP connection list"}
        connections.forEach{require(it.id.matches(Regex("[a-zA-Z0-9.-]{3,80}")) && it.name.length in 1..80 && it.endpoint.length<=2048){"Invalid MCP connection"};McpClient.endpointUri(it.endpoint)}
    }
    @Synchronized fun save(connections:List<McpConnection>){
        validate(connections);file.parentFile?.mkdirs()
        val json=JSONObject().put("schema",1).put("connections",JSONArray().apply{connections.forEach{put(JSONObject().put("id",it.id).put("name",it.name).put("endpoint",it.endpoint).put("selected",it.selected))}})
        val staging=File(file.parentFile,file.name+".pending")
        staging.outputStream().use{it.write(json.toString().toByteArray());it.fd.sync()}
        Files.move(staging.toPath(),file.toPath(),StandardCopyOption.REPLACE_EXISTING)
    }
    fun create(name:String,endpoint:String)=McpConnection("mcp."+UUID.randomUUID(),name.trim(),McpClient.endpointUri(endpoint).toString())
}
internal object McpSessions {
    private val clients=mutableMapOf<String,McpClient>()
    val revision=MutableStateFlow(0L)
    @Synchronized fun put(id:String,client:McpClient){clients[id]=client;revision.value++}
    @Synchronized fun get(id:String)=clients[id]
    @Synchronized fun disconnect(id:String){clients.remove(id);revision.value++}
}
