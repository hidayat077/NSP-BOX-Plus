package com.nspbox.plus

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.provider.Settings
import android.view.View
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import java.io.File

/** First-run setup: storage access, then the user's own prod/title keys (both optional to leave blank). */
class SetupActivity : AppCompatActivity() {

    private var pendingKeys: String? = null

    private val openDocument = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) onPicked(uri)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_setup)

        val prefs = getSharedPreferences("nspbox_ui", MODE_PRIVATE)
        findViewById<TextInputEditText>(R.id.prodPathSetup)
            .setText(prefs.getString("prod", "") ?: "")
        findViewById<TextInputEditText>(R.id.titlePathSetup)
            .setText(prefs.getString("title", "") ?: "")

        findViewById<MaterialButton>(R.id.pickProdBtn).setOnClickListener {
            pendingKeys = "prod"
            openDocument.launch(arrayOf("*/*"))
        }
        findViewById<MaterialButton>(R.id.pickTitleBtn).setOnClickListener {
            pendingKeys = "title"
            openDocument.launch(arrayOf("*/*"))
        }
        findViewById<MaterialButton>(R.id.grantBtn).setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                startActivity(
                    Intent(
                        Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                        Uri.parse("package:$packageName")
                    )
                )
            }
        }
        findViewById<MaterialButton>(R.id.finishBtn).setOnClickListener { finishSetup() }
        refresh()
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    private fun hasStorageAccess(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.R || Environment.isExternalStorageManager()

    private fun refresh() {
        val granted = hasStorageAccess()
        findViewById<TextView>(R.id.storageStatus)
            .setText(if (granted) R.string.setup_storage_granted else R.string.setup_storage_needed)
        findViewById<View>(R.id.grantBtn).visibility = if (granted) View.GONE else View.VISIBLE
        findViewById<MaterialButton>(R.id.finishBtn).isEnabled = granted
    }

    private fun fieldText(id: Int): String =
        findViewById<TextInputEditText>(id).text.toString().trim()

    private fun showError(message: String) {
        val error = findViewById<TextView>(R.id.setupError)
        error.text = message
        error.visibility = View.VISIBLE
    }

    private fun onPicked(uri: Uri) {
        val kind = pendingKeys ?: return
        val path = pathFromUri(uri)
        if (path == null || !File(path).exists()) {
            showError(getString(R.string.setup_pick_error))
            return
        }
        findViewById<TextView>(R.id.setupError).visibility = View.GONE
        findViewById<TextInputLayout>(if (kind == "prod") R.id.prodLayout else R.id.titleLayout).error = null
        findViewById<TextInputEditText>(if (kind == "prod") R.id.prodPathSetup else R.id.titlePathSetup)
            .setText(path)
    }

    private fun finishSetup() {
        val prod = fieldText(R.id.prodPathSetup)
        val title = fieldText(R.id.titlePathSetup)
        if (prod.isNotBlank() && !File(prod).exists()) {
            findViewById<TextInputLayout>(R.id.prodLayout).error = getString(R.string.keys_file_not_found)
            return
        }
        if (title.isNotBlank() && !File(title).exists()) {
            findViewById<TextInputLayout>(R.id.titleLayout).error = getString(R.string.keys_file_not_found)
            return
        }
        findViewById<TextView>(R.id.setupError).visibility = View.GONE
        getSharedPreferences("nspbox_ui", MODE_PRIVATE).edit()
            .putString("prod", prod)
            .putString("title", title)
            .putBoolean("use_title", title.isNotBlank())
            .putBoolean("setup_done", true)
            .apply()
        startActivity(Intent(this, MainActivity::class.java))
        finish()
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
}
