package com.openmine

import android.net.Uri
import androidx.test.platform.app.InstrumentationRegistry
import com.openmine.vault.*
import org.junit.Assert.*
import org.junit.Test

class VaultIndexTest {
    @Test fun refreshFindsChangesAndRemovesDeletedFiles() {
        val c=InstrumentationRegistry.getInstrumentation().context
        c.deleteDatabase("vault-reference.db")
        fun f(path:String, time:Long)=VaultFile(path,Uri.parse("content://fixture/"+path),"text/plain",time,8)
        try {
            VaultIndex(c).use { index ->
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
        } finally { c.deleteDatabase("vault-reference.db") }
    }
}
