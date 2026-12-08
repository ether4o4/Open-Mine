package com.openmine

import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URI
import java.util.concurrent.atomic.AtomicLong

internal data class McpTool(val name:String,val description:String,val schema:JSONObject)

/** Explicit Streamable HTTP MCP operations; never starts processes or follows redirects. */
internal class McpClient(endpoint:String,private val token:String="") {
    init{require(token.length<=8192 && token.none{it.code<32 || it.code==127}){"Invalid bearer token"}}
    val uri=endpointUri(endpoint)
    private val ids=AtomicLong()
    private var session:String?=null
    private var version="2025-06-18"
    var tools:List<McpTool> = emptyList(); private set
    fun connect(control:ModelRequestControl):List<McpTool>{
        val result=rpc("initialize",JSONObject().put("protocolVersion",version).put("capabilities",JSONObject())
            .put("clientInfo",JSONObject().put("name","Open Mine").put("version",BuildConfig.VERSION_NAME)),control)
        version=result.getString("protocolVersion")
        require(version in setOf("2025-03-26","2025-06-18")){"Server requires an unsupported MCP version: $version"}
        rpc("notifications/initialized",null,control,notification=true)
        val found=mutableListOf<McpTool>();var cursor:String?=null
        repeat(4){
            val page=rpc("tools/list",JSONObject().apply{cursor?.let{put("cursor",it)}},control)
            val list=page.optJSONArray("tools") ?: JSONArray()
            for(i in 0 until list.length()){
                val tool=list.getJSONObject(i);val name=tool.getString("name")
                require(name.length in 1..128 && found.none{it.name==name}){"Invalid or duplicate MCP tool name"}
                found.add(McpTool(name,tool.optString("description").take(2000),tool.optJSONObject("inputSchema") ?: JSONObject().put("type","object")))
                require(found.size<=128){"Server exceeds 128 tools"}
            }
            cursor=page.optString("nextCursor").takeIf{it.isNotBlank() && it!="null"}
            if(cursor==null){tools=found;return found}
        }
        error("MCP tool listing exceeds four pages")
    }
    fun call(name:String,args:JSONObject,control:ModelRequestControl):JSONObject {
        require(tools.any{it.name==name}){"Connect and select an advertised tool first"}
        require(args.toString().length<=8192){"Tool arguments exceed 8 KiB"}
        return rpc("tools/call",JSONObject().put("name",name).put("arguments",args),control)
    }
    private fun rpc(method:String,params:JSONObject?,control:ModelRequestControl,notification:Boolean=false):JSONObject {
        control.checkActive()
        val id=ids.incrementAndGet()
        val body=JSONObject().put("jsonrpc","2.0").put("method",method)
        if(!notification)body.put("id",id)
        params?.let{body.put("params",it)}
        val connection=uri.toURL().openConnection() as HttpURLConnection
        control.attach(connection)
        try{
            connection.requestMethod="POST";connection.doOutput=true;connection.instanceFollowRedirects=false
            connection.connectTimeout=10000;connection.readTimeout=20000
            connection.setRequestProperty("Content-Type","application/json")
            connection.setRequestProperty("Accept","application/json, text/event-stream")
            connection.setRequestProperty("MCP-Protocol-Version",version)
            session?.let{connection.setRequestProperty("Mcp-Session-Id",it)}
            if(token.isNotBlank())connection.setRequestProperty("Authorization","Bearer $token")
            connection.outputStream.use{it.write(body.toString().toByteArray(Charsets.UTF_8))}
            val status=connection.responseCode
            check(status in 200..299){"MCP HTTP $status. Check the server endpoint and its authentication; OAuth-only servers need an authorized gateway."}
            connection.getHeaderField("Mcp-Session-Id")?.let{require(it.length<=1024 && it.none{c->c.code<32}){"Invalid MCP session"};session=it}
            if(notification)return JSONObject()
            val result=connection.inputStream.bufferedReader().use{reader->
                if(connection.contentType.orEmpty().contains("text/event-stream",true)){
                    val event=StringBuilder();var count=0
                    while(true){
                        val line=StringBuilder();var eof=false
                        while(true){control.checkActive();val c=reader.read();if(c<0){eof=true;break};check(++count<=1024*1024){"MCP response exceeds 1 MiB"};if(c==10)break;line.append(c.toChar())}
                        val text=line.toString().removeSuffix("\r")
                        if(text.startsWith("data:")){if(event.isNotEmpty())event.append('\n');event.append(text.removePrefix("data:").removePrefix(" "))}
                        if(text.isEmpty() || eof){
                            if(event.isNotEmpty()){
                                val message=JSONObject(event.toString());event.setLength(0)
                                check(!message.has("method") || !message.has("id")){"Server-initiated MCP requests are not supported"}
                                if(message.opt("id")?.toString()==id.toString())return@use message
                            }
                        }
                        check(!eof){"MCP stream ended without its response"}
                    }
                    @Suppress("UNREACHABLE_CODE") JSONObject()
                }else{
                    val out=StringBuilder();val buffer=CharArray(4096)
                    while(true){control.checkActive();val n=reader.read(buffer);if(n<0)break;out.append(buffer,0,n);check(out.length<=1024*1024){"MCP response exceeds 1 MiB"}}
                    JSONObject(out.toString())
                }
            }
            check(result.optString("jsonrpc")=="2.0" && result.opt("id")?.toString()==id.toString()){"MCP response identity mismatch"}
            if(result.has("error")){
                val message=result.optJSONObject("error")?.optString("message").orEmpty()
                error("MCP rejected the request: "+(if(token.isBlank())message else message.replace(token,"[redacted]")).take(800))
            }
            return result.getJSONObject("result")
        }finally{control.detach(connection);connection.disconnect()}
    }
    companion object {
        fun endpointUri(input:String):URI {
            val uri=runCatching{URI(input.trim())}.getOrElse{error("Enter a valid MCP server URL")}
            val host=uri.host?.lowercase(java.util.Locale.ROOT)
            require(uri.scheme?.lowercase(java.util.Locale.ROOT) in setOf("https","http") && !host.isNullOrBlank()){"Use an HTTPS MCP endpoint, or exact phone loopback HTTP"}
            require(uri.scheme.equals("https",true) || host in setOf("127.0.0.1","localhost")){"Remote MCP servers require HTTPS"}
            require(uri.userInfo==null && uri.query==null && uri.fragment==null && (uri.port==-1 || uri.port in 1..65535)){"Put authentication in the token field; remove URL credentials, query or fragment"}
            return URI(uri.scheme.lowercase(java.util.Locale.ROOT),null,host,uri.port,uri.path.ifBlank{"/"},null,null)
        }
    }
}
