package com.openmine

import android.net.Uri
import androidx.test.platform.app.InstrumentationRegistry
import com.openmine.vault.*
import org.junit.Assert.*
import org.junit.Test
import java.util.UUID

class VaultIndexTest {
    @Test fun refreshFindsChangesAndRemovesDeletedFiles() {
        // Instrumentation executes as the target app, not the test package UID.
        // Use target-private storage and a unique disposable database so the
        // test can never delete the user's actual Obsidian index.
        val c=InstrumentationRegistry.getInstrumentation().targetContext
        val dbName="vault-test-"+UUID.randomUUID()+".db"
        fun f(path:String, time:Long)=VaultFile(path,Uri.parse("content://fixture/"+path),"text/plain",time,8)
        try {
            VaultIndex(c,dbName).use { index ->
                index.refresh("fixture-root",listOf(f("Music/README.md",1),f("Old.md",1))) {
                    ExtractedText(if(it.path=="Old.md")"obsolete" else "production workflow","Text indexed")
                }
                assertEquals("Music/README.md",index.search("production").first().path)
                assertTrue(index.read("Music/README.md").contains("workflow"))
                index.refresh("fixture-root",listOf(f("Music/README.md",2))) { ExtractedText("updated reference","Text indexed") }
                assertTrue(index.search("obsolete").isEmpty())
                assertTrue(index.search("workflow").isEmpty())
                assertEquals("Music/README.md",index.search("updated").first().path)
                assertTrue(runCatching { index.requireTree("another-root") }.isFailure)
            }
            // Reopening proves the cache survives closing the SQLite helper.
            VaultIndex(c,dbName).use { index ->
                index.requireTree("fixture-root")
                assertEquals("Music/README.md",index.search("updated").first().path)
                index.refresh("another-root",listOf(f("New.md",1))) { ExtractedText("different vault","Text indexed") }
                assertTrue(index.search("updated").isEmpty())
                assertEquals("New.md",index.search("different").first().path)
            }
        } finally { c.deleteDatabase(dbName) }
    }
}
