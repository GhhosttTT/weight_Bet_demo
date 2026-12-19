package com.weightloss.betting.util

import android.content.Context
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.os.LocaleListCompat

/** App-wide language state. Server auto-detection never overwrites a user choice. */
object LanguageManager {
    private const val PREFS = "language_preferences"
    private const val USER_LANGUAGE = "user_language"
    private const val AUTO_LANGUAGE = "auto_language"

    fun hasUserOverride(context: Context): Boolean =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).contains(USER_LANGUAGE)

    fun applyStored(context: Context) {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val language = prefs.getString(USER_LANGUAGE, null) ?: prefs.getString(AUTO_LANGUAGE, null)
        apply(language)
    }

    fun applyServerLanguage(context: Context, language: String) {
        if (hasUserOverride(context)) return
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putString(AUTO_LANGUAGE, language).apply()
        apply(language)
    }

    fun setUserLanguage(context: Context, language: String?) {
        val editor = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
        if (language.isNullOrBlank() || language == "auto") editor.remove(USER_LANGUAGE)
        else editor.putString(USER_LANGUAGE, language)
        editor.apply()
        apply(language)
    }

    private fun apply(language: String?) {
        AppCompatDelegate.setApplicationLocales(
            if (language.isNullOrBlank() || language == "auto") LocaleListCompat.getEmptyLocaleList()
            else LocaleListCompat.forLanguageTags(language)
        )
    }
}
