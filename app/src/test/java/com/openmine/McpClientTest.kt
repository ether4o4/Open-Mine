package com.openmine

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.net.ServerSocket
import java.net.InetAddress
import java.nio.file.Files
import java.util.concurrent.atomic.AtomicReference

class McpClientTest {
    @Test fun rejectsUnsafeEndpointsAndTokenHeaderInjection(){
        for(url in listOf("http://example.com/mcp","http://localhost.evil.test/mcp","http://127,0,0,1/mcp","https://user:pass@example.com/mcp","https://example.com/mcp?token=secret","https://example.com/mcp#fragment")){
            assertTrue(url,runCatching{McpClient.endpointUri(url)}.isFailure)
        }
        assertEquals("/mcp",McpClient.endpointUri("HTTPS://EXAMPLE.COM/mcp").path)
        assertTrue(runCatching{McpClient("http://localhost/mcp","token\r\nInjected: x")}.isFailure)
    }
    @Test fun settingsPreserveSelectionWithoutCredentialsAndRejectCorruptReplacement(){
        val folder=Files.createTempDirectory("mcp-config-").toFile()
        try{
            val file=folder.resolve("connections.json");val store=McpConnections(file)
            val config=store.create("Fixture","https://example.com/mcp").copy(selected=true)
            store.save(listOf(config));assertEquals(listOf(config),McpConnections(file).load())
            val original=file.readBytes()
            assertTrue(runCatching{store.save(listOf(config.copy(endpoint="http://remote.test/mcp")))}.isFailure)
            assertArrayEquals(original,file.readBytes())
            assertFalse(file.readText().contains("token"))
        }finally{folder.deleteRecursively()}
    }
    @Test fun realHttpAndSseHandshakeListsToolsThenRunsOnlyExplicitCalls(){
        val server=ServerSocket(0,4,InetAddress.getByName("127.0.0.1"))
        val failure=AtomicReference<Throwable>()
        val methods=java.util.Collections.synchronizedList(mutableListOf<String>())
        val worker=Thread{
            try{repeat(4){index->server.accept().use{socket->
                socket.soTimeout=5000
                val input=socket.getInputStream().bufferedReader()
                assertEquals("POST /mcp HTTP/1.1",input.readLine())
                val headers=mutableMapOf<String,String>()
                while(true){val line=input.readLine() ?: error("Missing HTTP headers");if(line.isEmpty())break;headers[line.substringBefore(':').lowercase()]=line.substringAfter(':').trim()}
                val chars=CharArray(headers.getValue("content-length").toInt());var count=0
                while(count<chars.size){val n=input.read(chars,count,chars.size-count);check(n>0);count+=n}
                val request=JSONObject(String(chars));val method=request.getString("method");methods.add(method)
                assertTrue(headers.getValue("accept").contains("text/event-stream"))
                if(index>0)assertEquals("fixture-session",headers["mcp-session-id"])
                val output=socket.getOutputStream()
                if(method=="notifications/initialized"){
                    output.write("HTTP/1.1 202 Accepted\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".toByteArray())
                }else{
                    val result=when(method){
                        "initialize"->JSONObject("{\"protocolVersion\":\"2025-06-18\",\"capabilities\":{\"tools\":{}},\"serverInfo\":{\"name\":\"fixture\",\"version\":\"1\"}}")
                        "tools/list"->JSONObject("{\"tools\":[{\"name\":\"read_fixture\",\"description\":\"Read fixture\",\"inputSchema\":{\"type\":\"object\"}}]}")
                        "tools/call"->{assertEquals("read_fixture",request.getJSONObject("params").getString("name"));JSONObject("{\"content\":[{\"type\":\"text\",\"text\":\"fixture result\"}]}")}
                        else->error("Unexpected method")
                    }
                    val reply=JSONObject().put("jsonrpc","2.0").put("id",request.get("id")).put("result",result).toString()
                    val type=if(method=="tools/list")"text/event-stream"else "application/json"
                    val body=if(type=="text/event-stream")"event: message\r\ndata: {\"jsonrpc\":\"2.0\",\"method\":\"notifications/progress\",\"params\":{}}\r\n\r\ndata: $reply\r\n\r\n"else reply
                    val bytes=body.toByteArray()
                    output.write("HTTP/1.1 200 OK\r\nContent-Type: $type\r\nMcp-Session-Id: fixture-session\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray());output.write(bytes)
                }
                output.flush()
            }}}catch(e:Throwable){failure.set(e)}
        }.apply{isDaemon=true;start()}
        try{
            val client=McpClient("http://127.0.0.1:${server.localPort}/mcp")
            val tools=ModelRequestControl(10000).use{client.connect(it)}
            assertEquals(listOf("read_fixture"),tools.map{it.name})
            assertEquals(listOf("initialize","notifications/initialized","tools/list"),methods.toList())
            assertTrue(runCatching{ModelRequestControl(1000).use{client.call("unknown",JSONObject(),it)}}.isFailure)
            val result=ModelRequestControl(10000).use{client.call("read_fixture",JSONObject(),it)}
            assertEquals("fixture result",result.getJSONArray("content").getJSONObject(0).getString("text"))
            worker.join(1000);assertNull(failure.get())
        }finally{server.close();worker.join(1000)}
    }
}
