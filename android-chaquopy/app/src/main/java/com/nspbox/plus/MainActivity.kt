package com.nspbox.plus

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.provider.Settings
import android.widget.Button
import android.widget.EditText
import android.widget.Spinner
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

class MainActivity : AppCompatActivity() {

    private val keepOpen = mutableListOf<android.os.ParcelFileDescriptor>()
    private var pendingTarget: EditText? = null

    private val openDocument = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) onPicked(uri)
    }

    private val openTree = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri: Uri? ->
        if (uri == null) return@registerForActivityResult
        try {
            val path = pathFromTreeUri(uri)
            if (path != null) {
                findViewById<EditText>(R.id.outputDir).setText(path)
                status("Output folder: $path")
            } else {
                status("Could not resolve that folder; type the path manually")
            }
        } catch (e: Exception) {
            status("Folder picker error: ${e.message}")
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        instance = this
        if (!Python.isStarted()) Python.start(AndroidPlatform(this))
        // Load the Python bridge at startup so its diagnostics reach logcat.
        Python.getInstance().getModule("extractor")

        val outputDir = File(getExternalFilesDir(null), "NSP-Box")
        outputDir.mkdirs()
        findViewById<EditText>(R.id.outputDir).setText(outputDir.absolutePath)
        findViewById<EditText>(R.id.outputName).setText("ExtractedGame")

        bindPicker(R.id.pickBase, R.id.basePath)
        bindPicker(R.id.pickUpdate, R.id.updatePath)
        bindPicker(R.id.pickProd, R.id.prodPath)
        bindPicker(R.id.pickTitle, R.id.titlePath)
        findViewById<Button>(R.id.pickOutput).setOnClickListener { openTree.launch(null) }

        findViewById<Button>(R.id.extract).setOnClickListener { startExtraction() }
        findViewById<Button>(R.id.grantAccess).setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                startActivity(
                    Intent(
                        Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                        Uri.parse("package:$packageName")
                    )
                )
            }
        }
        checkAccess()
    }

    override fun onResume() {
        super.onResume()
        checkAccess()
    }

    private fun hasStorageAccess(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.R || Environment.isExternalStorageManager()

    private fun checkAccess() {
        val granted = hasStorageAccess()
        findViewById<Button>(R.id.grantAccess).isEnabled = !granted
        status(if (granted) "Ready — storage access granted" else "Grant 'All files access' to read NSPs from storage")
    }

    override fun onDestroy() {
        instance = null
        keepOpen.forEach { it.close() }
        keepOpen.clear()
        super.onDestroy()
    }

    private fun bindPicker(buttonId: Int, targetId: Int) {
        findViewById<Button>(buttonId).setOnClickListener {
            pendingTarget = findViewById(targetId)
            openDocument.launch(arrayOf("*/*"))
        }
    }

    private fun onPicked(uri: Uri) {
        val target = pendingTarget ?: return
        try {
            // Prefer the real filesystem path: SAF file descriptors cannot be
            // reopened through /proc/self/fd on many providers.
            val path = pathFromUri(uri)
            if (path != null && File(path).exists()) {
                target.setText(path)
                if (target.id == R.id.basePath) {
                    val picked = File(path)
                    picked.parent?.let { findViewById<EditText>(R.id.outputDir).setText(it) }
                    findViewById<EditText>(R.id.outputName).setText(picked.nameWithoutExtension)
                }
                status("Selected: $path")
                return
            }

            // Fallback for providers which expose no path at all.
            val descriptor = contentResolver.openFileDescriptor(uri, "r") ?: return
            keepOpen.add(descriptor)
            val fdPath = Python.getInstance().getModule("extractor")
                .callAttr("register_fd", descriptor.fd, uri.lastPathSegment ?: "picked")
                .toString()
            target.setText(fdPath)
            status("Selected by descriptor: $fdPath (output folder may need manual entry)")
        } catch (e: Exception) {
            status("Picker error: ${e.message}")
        }
    }

    private fun pathFromTreeUri(uri: Uri): String? {
        try {
            val id = DocumentsContract.getTreeDocumentId(uri)
            if (id.startsWith("raw:")) return id.removePrefix("raw:")
            val parts = id.split(":", limit = 2)
            if (parts.size == 2 && parts[0] in setOf("primary", "home", "documents")) {
                val base = if (parts[0] == "documents") "/storage/emulated/0/Documents/"
                           else "/storage/emulated/0/"
                return base + parts[1]
            }
        } catch (_: Exception) {
        }
        return null
    }

    private fun pathFromUri(uri: Uri): String? {
        try {
            val id = DocumentsContract.getDocumentId(uri)
            if (id.startsWith("raw:")) return id.removePrefix("raw:")
            val parts = id.split(":", limit = 2)
            if (parts.size == 2 && parts[0] in setOf("primary", "home", "documents")) {
                val base = if (parts[0] == "documents") "/storage/emulated/0/Documents/"
                           else "/storage/emulated/0/"
                return base + parts[1]
            }
        } catch (_: Exception) {
            // MediaStore URIs are not SAF documents.
        }

        if (uri.toString().contains("downloads")) {
            val dataColumn = MediaStore.MediaColumns.DATA
            contentResolver.query(uri, arrayOf(dataColumn), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val index = cursor.getColumnIndex(dataColumn)
                    if (index >= 0) return cursor.getString(index)
                }
            }
        }
        return null
    }

    private fun startExtraction() {
        if (!hasStorageAccess()) {
            status("Grant 'All files access' first")
            return
        }
        val base = text(R.id.basePath)
        if (base.isBlank()) {
            status("Choose a base NSP first")
            return
        }
        status("Running…")
        Thread {
            try {
                val module = Python.getInstance().getModule("extractor")
                val result = module.callAttr(
                    "run",
                    base,
                    text(R.id.updatePath),
                    text(R.id.prodPath),
                    text(R.id.titlePath),
                    text(R.id.outputDir),
                    text(R.id.outputName),
                    findViewById<Spinner>(R.id.outputType).selectedItem.toString(),
                ).toString()
                jobFinished(result)
            } catch (e: Exception) {
                jobFinished("Error: ${e.message}")
            }
        }.start()
    }

    private fun text(id: Int): String = findViewById<EditText>(id).text.toString().trim()

    private fun status(message: String) {
        findViewById<TextView>(R.id.status).text = message
    }

    companion object {
        private var instance: MainActivity? = null

        @JvmStatic
        fun updateProgress(message: String, percent: Int) {
            instance?.runOnUiThread {
                instance?.findViewById<TextView>(R.id.status)?.text = "$message ($percent%)"
            }
        }

        @JvmStatic
        fun jobFinished(result: String) {
            instance?.runOnUiThread {
                instance?.findViewById<TextView>(R.id.status)?.text = result
            }
        }
    }
}
