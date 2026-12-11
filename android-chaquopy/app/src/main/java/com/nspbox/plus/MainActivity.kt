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
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.google.android.material.button.MaterialButton
import com.google.android.material.button.MaterialButtonToggleGroup
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.progressindicator.LinearProgressIndicator
import com.google.android.material.switchmaterial.SwitchMaterial
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import java.io.File
import org.json.JSONArray

class MainActivity : AppCompatActivity() {

    private val keepOpen = mutableListOf<android.os.ParcelFileDescriptor>()
    private val dlcPaths = mutableListOf<String>()
    private var running = false
    private var pendingRow: FileRow? = null

    private lateinit var baseRow: FileRow
    private lateinit var updateRow: FileRow
    private lateinit var prodRow: FileRow
    private lateinit var titleRow: FileRow
    private lateinit var outRow: FileRow

    private val openDocument = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) onPicked(uri)
    }

    private val openMultipleDocuments =
        registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
            if (uris.isNotEmpty()) onDlcPicked(uris)
        }

    private val openTree = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri: Uri? ->
        if (uri == null) return@registerForActivityResult
        try {
            val path = pathFromTreeUri(uri)
            if (path != null) {
                outRow.show(path)
                savePrefs()
                refresh()
            } else {
                toast(getString(R.string.status_folder_unresolved))
            }
        } catch (e: Exception) {
            toast(getString(R.string.status_folder_error, e.message))
        }
    }

    /** One file row: filename in the box, its folder as supporting text; the pencil toggles manual path entry. */
    private inner class FileRow(val layout: TextInputLayout, val edit: TextInputEditText) {
        var path: String = ""
        var manual: Boolean = false

        fun show(newPath: String) {
            path = newPath
            manual = false
            edit.isFocusable = false
            edit.isFocusableInTouchMode = false
            edit.isCursorVisible = false
            layout.endIconDrawable = ContextCompat.getDrawable(this@MainActivity, R.drawable.ic_edit)
            layout.endIconContentDescription = getString(R.string.edit_path)
            if (newPath.isBlank()) {
                edit.setText("")
                layout.helperText = null
            } else {
                val f = File(newPath)
                edit.setText(f.name.ifBlank { newPath })
                layout.helperText = f.parent ?: newPath
            }
        }

        fun fullPath(): String = if (manual) edit.text.toString().trim() else path

        fun validateMissing() {
            layout.error = if (path.isNotBlank() && !manual && !File(path).exists())
                getString(R.string.keys_file_not_found) else null
        }

        fun toggleManual() {
            if (manual) exitManual() else enterManual()
        }

        private fun enterManual() {
            manual = true
            edit.setText(path)
            edit.isFocusable = true
            edit.isFocusableInTouchMode = true
            edit.isCursorVisible = true
            layout.endIconDrawable = ContextCompat.getDrawable(this@MainActivity, R.drawable.ic_check)
            layout.endIconContentDescription = getString(R.string.done_editing)
            layout.helperText = getString(R.string.hint_manual_path)
            edit.requestFocus()
            edit.setSelection(edit.text?.length ?: 0)
            (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager)
                .showSoftInput(edit, InputMethodManager.SHOW_IMPLICIT)
        }

        private fun exitManual() {
            manual = false
            val typed = edit.text.toString().trim()
            edit.clearFocus()
            (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager)
                .hideSoftInputFromWindow(edit.windowToken, 0)
            show(typed)
            savePrefs()
            refresh()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!getSharedPreferences("nspbox_ui", MODE_PRIVATE).getBoolean("setup_done", false)) {
            startActivity(Intent(this, SetupActivity::class.java))
            finish()
            return
        }
        setContentView(R.layout.activity_main)
        instance = this
        if (!Python.isStarted()) Python.start(AndroidPlatform(this))
        // Load the Python bridge at startup so its diagnostics reach logcat.
        Python.getInstance().getModule("extractor")

        baseRow = FileRow(findViewById(R.id.baseLayout), findViewById(R.id.basePath))
        updateRow = FileRow(findViewById(R.id.updateLayout), findViewById(R.id.updatePath))
        prodRow = FileRow(findViewById(R.id.prodLayout), findViewById(R.id.prodPath))
        titleRow = FileRow(findViewById(R.id.titleLayout), findViewById(R.id.titlePath))
        outRow = FileRow(findViewById(R.id.outLayout), findViewById(R.id.outputDir))

        bindRow(baseRow) { openDocumentFor(baseRow) }
        bindRow(updateRow) { openDocumentFor(updateRow) }
        bindRow(prodRow) { openDocumentFor(prodRow) }
        bindRow(titleRow) { openDocumentFor(titleRow) }
        bindRow(outRow) { openTree.launch(null) }

        findViewById<MaterialButton>(R.id.pickDlc).setOnClickListener {
            openMultipleDocuments.launch(arrayOf("*/*"))
        }
        findViewById<MaterialButton>(R.id.addMoreDlc).setOnClickListener {
            openMultipleDocuments.launch(arrayOf("*/*"))
        }
        findViewById<MaterialButton>(R.id.clearDlc).setOnClickListener {
            dlcPaths.clear()
            rebuildDlcChips()
            savePrefs()
            refresh()
        }

        findViewById<MaterialButton>(R.id.extractBtn).setOnClickListener { startExtraction() }
        findViewById<MaterialButton>(R.id.grantAccess).setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                startActivity(
                    Intent(
                        Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                        Uri.parse("package:$packageName")
                    )
                )
            }
        }
        findViewById<MaterialButton>(R.id.openOutputBtn).setOnClickListener { openOutputFolder() }

        findViewById<MaterialButtonToggleGroup>(R.id.modeToggle)
            .addOnButtonCheckedListener { _, _, _ ->
                rebuildDlcChips()
                refresh()
                savePrefs()
            }
        findViewById<MaterialButtonToggleGroup>(R.id.outputToggle)
            .addOnButtonCheckedListener { _, _, _ ->
                refresh()
                savePrefs()
            }
        findViewById<SwitchMaterial>(R.id.useTitleKeys)
            .setOnCheckedChangeListener { _, _ ->
                refresh()
                savePrefs()
            }

        restorePrefs()
        rebuildDlcChips()
        refresh()
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    override fun onPause() {
        super.onPause()
        if (::baseRow.isInitialized) savePrefs()
    }

    override fun onDestroy() {
        instance = null
        keepOpen.forEach { it.close() }
        keepOpen.clear()
        super.onDestroy()
    }

    private fun bindRow(row: FileRow, pick: () -> Unit) {
        val open = View.OnClickListener { if (!row.manual && !running) pick() }
        row.layout.setOnClickListener(open)
        row.edit.setOnClickListener(open)
        row.layout.setEndIconOnClickListener { if (!running) row.toggleManual() }
    }

    private fun openDocumentFor(row: FileRow) {
        pendingRow = row
        openDocument.launch(arrayOf("*/*"))
    }

    private fun hasStorageAccess(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.R || Environment.isExternalStorageManager()

    private fun isDlcMode(): Boolean =
        findViewById<MaterialButtonToggleGroup>(R.id.modeToggle).checkedButtonId == R.id.modeDlc

    private fun outputType(): String = when (
        findViewById<MaterialButtonToggleGroup>(R.id.outputToggle).checkedButtonId
    ) {
        R.id.typeNup -> "NUP"
        R.id.typeNsp -> "NSP"
        else -> "Folder"
    }

    private fun titleKeysPath(): String =
        if (findViewById<SwitchMaterial>(R.id.useTitleKeys).isChecked) titleRow.fullPath() else ""

    private fun refresh() {
        prodRow.validateMissing()
        titleRow.validateMissing()
        val granted = hasStorageAccess()
        findViewById<View>(R.id.permissionBanner).visibility = if (granted) View.GONE else View.VISIBLE
        val dlcMode = isDlcMode()
        findViewById<View>(R.id.cardGameFiles).visibility = if (dlcMode) View.GONE else View.VISIBLE
        findViewById<View>(R.id.cardDlc).visibility = if (dlcMode) View.VISIBLE else View.GONE
        val useTitle = findViewById<SwitchMaterial>(R.id.useTitleKeys).isChecked
        findViewById<View>(R.id.titleRowHolder).visibility = if (useTitle) View.VISIBLE else View.GONE
        val showName = !dlcMode || outputType() != "NSP"
        findViewById<View>(R.id.nameLayout).visibility = if (showName) View.VISIBLE else View.GONE
        val btn = findViewById<MaterialButton>(R.id.extractBtn)
        btn.isEnabled = !running && granted &&
            if (dlcMode) dlcPaths.isNotEmpty() else baseRow.fullPath().isNotBlank()
        if (!running) {
            btn.text = when {
                dlcMode && dlcPaths.size == 1 -> getString(R.string.action_convert_one)
                dlcMode -> getString(R.string.action_convert_many, dlcPaths.size)
                else -> getString(R.string.action_extract_game)
            }
        }
    }

    private fun rebuildDlcChips() {
        val group = findViewById<ChipGroup>(R.id.dlcChips)
        group.removeAllViews()
        for (path in dlcPaths.toList()) {
            val name = File(path).name
            val shown = if (name.length > 44) name.take(22) + "…" + name.takeLast(20) else name
            val chip = Chip(this).apply {
                text = shown
                isCloseIconVisible = true
                setOnCloseIconClickListener {
                    dlcPaths.remove(path)
                    rebuildDlcChips()
                    savePrefs()
                    refresh()
                }
            }
            group.addView(chip)
        }
        val empty = dlcPaths.isEmpty()
        findViewById<TextView>(R.id.dlcEmpty).visibility = if (empty) View.VISIBLE else View.GONE
        findViewById<View>(R.id.addMoreDlc).visibility = if (empty) View.GONE else View.VISIBLE
        findViewById<View>(R.id.clearDlc).visibility = if (empty) View.GONE else View.VISIBLE
        val count = findViewById<TextView>(R.id.dlcCount)
        if (empty) {
            count.visibility = View.GONE
        } else {
            count.visibility = View.VISIBLE
            count.text = getString(R.string.dlc_count, dlcPaths.size)
        }
    }

    private fun toast(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show()
    }

    private fun onPicked(uri: Uri) {
        val row = pendingRow ?: return
        try {
            // Prefer the real filesystem path: SAF file descriptors cannot be
            // reopened through /proc/self/fd on many providers.
            val path = pathFromUri(uri)
            if (path != null && File(path).exists()) {
                row.show(path)
                if (row === baseRow) {
                    dlcPaths.clear()
                    rebuildDlcChips()
                    val picked = File(path)
                    picked.parent?.let { outRow.show(it) }
                    findViewById<EditText>(R.id.outputName).setText(picked.nameWithoutExtension)
                }
                savePrefs()
                refresh()
                return
            }

            // Fallback for providers which expose no path at all.
            val descriptor = contentResolver.openFileDescriptor(uri, "r") ?: return
            keepOpen.add(descriptor)
            val fdPath = Python.getInstance().getModule("extractor")
                .callAttr("register_fd", descriptor.fd, uri.lastPathSegment ?: "picked")
                .toString()
            row.show(fdPath)
            savePrefs()
            refresh()
        } catch (e: Exception) {
            toast(getString(R.string.status_picker_error, e.message))
        }
    }

    private fun onDlcPicked(uris: List<Uri>) {
        val picked = mutableListOf<String>()
        var firstRealPath = false
        try {
            for (uri in uris) {
                val path = pathFromUri(uri)
                if (path != null && File(path).exists()) {
                    if (picked.isEmpty() && dlcPaths.isEmpty()) firstRealPath = true
                    picked.add(path)
                    continue
                }
                val descriptor = contentResolver.openFileDescriptor(uri, "r") ?: continue
                keepOpen.add(descriptor)
                val fdPath = Python.getInstance().getModule("extractor")
                    .callAttr("register_fd", descriptor.fd, uri.lastPathSegment ?: "picked-dlc")
                    .toString()
                picked.add(fdPath)
            }
        } catch (e: Exception) {
            toast(getString(R.string.status_picker_error, e.message))
            return
        }
        val fresh = picked.filter { it !in dlcPaths }
        if (fresh.isEmpty()) {
            toast(getString(R.string.status_dlc_unresolved))
            return
        }
        val wasEmpty = dlcPaths.isEmpty()
        dlcPaths.addAll(fresh)
        if (wasEmpty) {
            val first = File(fresh[0])
            if (firstRealPath) {
                first.parent?.let { outRow.show(it) }
            }
            findViewById<EditText>(R.id.outputName).setText(first.nameWithoutExtension)
        }
        rebuildDlcChips()
        savePrefs()
        refresh()
        toast(getString(R.string.status_dlc_selected, dlcPaths.size))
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

    private fun setRunning(value: Boolean) {
        running = value
        findViewById<View>(R.id.contentRoot).isEnabled = !value
        findViewById<View>(R.id.modeToggle).isEnabled = !value
        findViewById<LinearProgressIndicator>(R.id.progress).visibility =
            if (value) View.VISIBLE else View.GONE
        if (!value) {
            findViewById<LinearProgressIndicator>(R.id.progress).isIndeterminate = true
        }
        refresh()
    }

    private fun showResult(text: String, failed: Boolean) {
        findViewById<View>(R.id.cardResult).visibility = View.VISIBLE
        findViewById<TextView>(R.id.resultTitle)
            .setText(if (failed) R.string.result_failed else R.string.result_done)
        findViewById<TextView>(R.id.resultText).text = text
        val out = outRow.fullPath()
        findViewById<View>(R.id.openOutputBtn).visibility =
            if (!failed && out.isNotBlank() && File(out).exists()) View.VISIBLE else View.GONE
    }

    private fun onProgress(message: String, percent: Int) {
        val progress = findViewById<LinearProgressIndicator>(R.id.progress)
        progress.visibility = View.VISIBLE
        if (percent in 1..99) {
            progress.isIndeterminate = false
            progress.setProgressCompat(percent, true)
            findViewById<MaterialButton>(R.id.extractBtn).text =
                getString(R.string.action_working_pct, percent)
        } else {
            progress.isIndeterminate = true
            findViewById<MaterialButton>(R.id.extractBtn).text = getString(R.string.action_working)
        }
        findViewById<View>(R.id.cardResult).visibility = View.VISIBLE
        findViewById<TextView>(R.id.resultTitle).setText(R.string.action_working)
        findViewById<TextView>(R.id.resultText).text = message
        findViewById<View>(R.id.openOutputBtn).visibility = View.GONE
    }

    private fun onFinished(result: String) {
        setRunning(false)
        showResult(result, result.startsWith("Error"))
    }

    private fun openOutputFolder() {
        val dir = File(outRow.fullPath())
        try {
            val uri = FileProvider.getUriForFile(this, "$packageName.files", dir)
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "resource/folder")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(intent)
        } catch (e: Exception) {
            toast(getString(R.string.open_folder_failed))
        }
    }

    private fun startExtraction() {
        if (running) return
        if (!hasStorageAccess()) {
            showResult(getString(R.string.status_grant_first), true)
            return
        }
        val type = outputType()
        val outDir = outRow.fullPath()
        val name = text(R.id.outputName)
        val prod = prodRow.fullPath()
        val title = titleKeysPath()
        if (!isDlcMode() && baseRow.fullPath().isBlank()) {
            showResult(getString(R.string.status_choose_base), true)
            return
        }
        setRunning(true)
        findViewById<View>(R.id.cardResult).visibility = View.GONE
        Thread {
            try {
                val module = Python.getInstance().getModule("extractor")
                val result = if (isDlcMode() && dlcPaths.isNotEmpty()) {
                    module.callAttr(
                        "run_dlc",
                        dlcPaths.toTypedArray(),
                        prod,
                        title,
                        outDir,
                        name,
                        type,
                    ).toString()
                } else {
                    val base = baseRow.fullPath()
                    module.callAttr(
                        "run",
                        base,
                        updateRow.fullPath(),
                        prod,
                        title,
                        outDir,
                        name,
                        type,
                    ).toString()
                }
                jobFinished(result)
            } catch (e: Exception) {
                jobFinished(getString(R.string.error_job, e.message))
            }
        }.start()
    }

    private fun text(id: Int): String = findViewById<EditText>(id).text.toString().trim()

    private fun prefs() = getSharedPreferences("nspbox_ui", MODE_PRIVATE)

    private fun savePrefs() {
        prefs().edit()
            .putBoolean("dlc_mode", isDlcMode())
            .putString("prod", prodRow.fullPath())
            .putString("title", titleRow.fullPath())
            .putBoolean("use_title", findViewById<SwitchMaterial>(R.id.useTitleKeys).isChecked)
            .putString("output_dir", outRow.fullPath())
            .putString("output_name", text(R.id.outputName))
            .putString("output_type", outputType())
            .putString("dlc_paths", JSONArray(dlcPaths).toString())
            .apply()
    }

    private fun restorePrefs() {
        val p = prefs()
        val defaultOut = File(getExternalFilesDir(null), "NSP-Box").absolutePath
        prodRow.show(p.getString("prod", "") ?: "")
        titleRow.show(p.getString("title", "") ?: "")
        findViewById<SwitchMaterial>(R.id.useTitleKeys).isChecked = p.getBoolean("use_title", false)
        val savedOut = p.getString("output_dir", "") ?: ""
        outRow.show(savedOut.ifBlank { defaultOut })
        findViewById<EditText>(R.id.outputName)
            .setText(p.getString("output_name", "ExtractedGame") ?: "ExtractedGame")
        try {
            val arr = JSONArray(p.getString("dlc_paths", "[]") ?: "[]")
            for (i in 0 until arr.length()) {
                val path = arr.optString(i)
                if (path.isNotBlank() && File(path).exists() && path !in dlcPaths) dlcPaths.add(path)
            }
        } catch (_: Exception) {
        }
        findViewById<MaterialButtonToggleGroup>(R.id.modeToggle)
            .check(if (p.getBoolean("dlc_mode", false)) R.id.modeDlc else R.id.modeGame)
        findViewById<MaterialButtonToggleGroup>(R.id.outputToggle).check(
            when (p.getString("output_type", "Folder")) {
                "NUP" -> R.id.typeNup
                "NSP" -> R.id.typeNsp
                else -> R.id.typeFolder
            }
        )
    }

    companion object {
        private var instance: MainActivity? = null

        @JvmStatic
        fun updateProgress(message: String, percent: Int) {
            instance?.runOnUiThread { instance?.onProgress(message, percent) }
        }

        @JvmStatic
        fun jobFinished(result: String) {
            instance?.runOnUiThread { instance?.onFinished(result) }
        }
    }
}
