package com.nspbox.plus

import android.net.Uri
import android.os.Bundle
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

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        instance = this
        if (!Python.isStarted()) Python.start(AndroidPlatform(this))

        val outputDir = File(getExternalFilesDir(null), "NSP-Box")
        outputDir.mkdirs()
        findViewById<EditText>(R.id.outputDir).setText(outputDir.absolutePath)
        findViewById<EditText>(R.id.outputName).setText("ExtractedGame")

        bindPicker(R.id.pickBase, R.id.basePath)
        bindPicker(R.id.pickUpdate, R.id.updatePath)
        bindPicker(R.id.pickProd, R.id.prodPath)
        bindPicker(R.id.pickTitle, R.id.titlePath)

        findViewById<Button>(R.id.extract).setOnClickListener { startExtraction() }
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
            val descriptor = contentResolver.openFileDescriptor(uri, "r") ?: return
            keepOpen.add(descriptor)
            val module = Python.getInstance().getModule("extractor")
            val path = module.callAttr(
                "register_fd", descriptor.fd, uri.lastPathSegment ?: "picked"
            ).toString()
            target.setText(path)
            status("Selected: $path")
        } catch (e: Exception) {
            status("Picker error: ${e.message}")
        }
    }

    private fun startExtraction() {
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
