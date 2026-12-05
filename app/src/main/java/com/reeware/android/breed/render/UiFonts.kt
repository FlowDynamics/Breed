package com.reeware.android.breed.render

import android.app.AlertDialog
import android.content.Context
import android.graphics.Typeface
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.TextView

/**
 * Zentrale Offline-Schriftarten für den düsteren Weltraum-/Alien-Stil von BREED (SIL OFL 1.1):
 * - [displayBlack] / [displayBold] (**Orbitron**): Futuristische Orbital-Titelschrift für Logo,
 *   Sektor-Überschriften, Raumtitel und Dialog-Header.
 * - [hudBold] / [hudSemiBold] / [body] (**Chakra Petch**): Kantige, gestochen scharfe Sci-Fi-HUD-
 *   Schrift mit voller Umlaut-Unterstützung (ÄÖÜäöüß) für Buttons, Badges, Karten und Fließtext.
 */
object UiFonts {

    @Volatile
    private var initialized = false

    @Volatile
    var displayBlack: Typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
        private set

    @Volatile
    var displayBold: Typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
        private set

    @Volatile
    var hudBold: Typeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
        private set

    @Volatile
    var hudSemiBold: Typeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
        private set

    @Volatile
    var body: Typeface = Typeface.create(Typeface.MONOSPACE, Typeface.NORMAL)
        private set

    fun init(context: Context) {
        if (initialized) return
        synchronized(this) {
            if (initialized) return
            val am = context.applicationContext.assets
            displayBlack = loadAsset(am, "fonts/orbitron_black.ttf", Typeface.SANS_SERIF, Typeface.BOLD)
            displayBold = loadAsset(am, "fonts/orbitron_bold.ttf", Typeface.SANS_SERIF, Typeface.BOLD)
            hudBold = loadAsset(am, "fonts/chakra_petch_bold.ttf", Typeface.MONOSPACE, Typeface.BOLD)
            hudSemiBold = loadAsset(am, "fonts/chakra_petch_semibold.ttf", Typeface.MONOSPACE, Typeface.BOLD)
            body = loadAsset(am, "fonts/chakra_petch_regular.ttf", Typeface.MONOSPACE, Typeface.NORMAL)
            initialized = true
        }
    }

    private fun loadAsset(
        am: android.content.res.AssetManager,
        path: String,
        fallbackFamily: Typeface,
        fallbackStyle: Int
    ): Typeface = runCatching {
        Typeface.createFromAsset(am, path)
    }.getOrElse {
        Typeface.create(fallbackFamily, fallbackStyle)
    }

    /** Wendet die Sci-Fi-Schriften sauber auf Titel, Text und Buttons eines angezeigten [AlertDialog]s an. */
    fun styleDialog(dialog: AlertDialog) {
        val alertTitleId = dialog.context.resources.getIdentifier("alertTitle", "id", "android")
        if (alertTitleId != 0) {
            dialog.findViewById<TextView>(alertTitleId)?.apply {
                typeface = displayBold
                letterSpacing = 0.04f
            }
        }
        dialog.findViewById<TextView>(android.R.id.message)?.apply {
            typeface = body
        }
        for (which in intArrayOf(
            AlertDialog.BUTTON_POSITIVE,
            AlertDialog.BUTTON_NEGATIVE,
            AlertDialog.BUTTON_NEUTRAL
        )) {
            dialog.getButton(which)?.apply {
                typeface = hudBold
                isAllCaps = false
                letterSpacing = 0.04f
            }
        }
        dialog.findViewById<View>(android.R.id.list)?.let { applyRecursive(it) }
    }

    private fun applyRecursive(view: View) {
        when (view) {
            is Button -> view.typeface = hudBold
            is TextView -> view.typeface = hudSemiBold
            is ViewGroup -> {
                for (i in 0 until view.childCount) {
                    applyRecursive(view.getChildAt(i))
                }
            }
        }
    }
}
