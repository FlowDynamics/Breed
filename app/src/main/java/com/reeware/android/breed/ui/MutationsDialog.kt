package com.reeware.android.breed.ui

import android.app.AlertDialog
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.reeware.android.breed.engine.*
import com.reeware.android.breed.render.AssetSpriteBank
import com.reeware.android.breed.render.UiFonts

/**
 * Zeigt alle festen Art-Mutations-Bäume (5 Basis-Arten + 2 optionale Shop-Elite-Arten;
 * strikt ohne Arten-Kreuzung) zweisprachig (DE & EN) an.
 */
object MutationsDialog {

    private const val ALPHA_COST = 40

    fun show(
        context: Context,
        getProgress: () -> CampaignProgress,
        ownedProductIds: Set<String> = emptySet(),
        onOpenShop: (() -> Unit)? = null,
        onUpdateProgress: (CampaignProgress) -> Unit
    ) {
        val scroll = ScrollView(context).apply {
            setBackgroundColor(UiTheme.BG_VOID)
            setPadding(24, 18, 24, 18)
        }
        val container = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
        }
        scroll.addView(container)

        lateinit var dialog: AlertDialog

        fun rebuildContent() {
            container.removeAllViews()
            val progress = getProgress()

            container.addView(TextView(context).apply {
                text = GameLocale.tr(
                    "MUTAGENE VERFÜGBAR: ${progress.mutagens}",
                    "MUTAGENS AVAILABLE: ${progress.mutagens}"
                )
                setTextColor(UiTheme.ACCENT_ALIEN)
                textSize = 14.5f
                typeface = UiFonts.displayBold
                letterSpacing = 0.03f
                setPadding(4, 0, 4, 10)
            })

            container.addView(TextView(context).apply {
                text = GameLocale.tr(
                    "Jede Alien-Art besitzt ihren eigenen, festen Mutations-Baum (keine Arten-Kreuzung).",
                    "Each alien species has its own fixed mutation tree (no cross-breeding)."
                )
                setTextColor(UiTheme.TEXT_MUTED)
                textSize = 12f
                typeface = UiFonts.body
                setPadding(4, 0, 4, 16)
            })

            for (species in AlienSpecies.entries) {
                val speciesUnlocked = ShopProduct.isSpeciesUnlocked(species, ownedProductIds)
                val accent = species.accentColorHex.toInt()
                val card = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(18, 14, 18, 14)
                    background = GradientDrawable().apply {
                        setColor(UiTheme.BG_CARD)
                        cornerRadius = 16f
                        setStroke(3, if (speciesUnlocked) accent else UiTheme.BORDER_STEEL)
                    }
                    val lp = LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT
                    )
                    lp.bottomMargin = 16
                    layoutParams = lp
                }

                val headerRow = LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(0, 0, 0, 10)
                }
                val portraitBmp = AssetSpriteBank.getAlienPortrait(species)
                if (portraitBmp != null) {
                    val pSize = UiTheme.dp(context, 56)
                    headerRow.addView(ImageView(context).apply {
                        setImageBitmap(portraitBmp)
                        scaleType = ImageView.ScaleType.CENTER_CROP
                        setPadding(3, 3, 3, 3)
                        background = GradientDrawable().apply {
                            setColor(Color.parseColor("#0B1118"))
                            cornerRadius = 12f
                            setStroke(2, if (speciesUnlocked) accent else UiTheme.BORDER_STEEL)
                        }
                        clipToOutline = true
                        layoutParams = LinearLayout.LayoutParams(pSize, pSize).apply {
                            rightMargin = UiTheme.dp(context, 12)
                        }
                    })
                }
                val titleCol = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                }
                titleCol.addView(TextView(context).apply {
                    val lockSuffix = if (speciesUnlocked) "" else GameLocale.tr(" [SHOP 🔒]", " [SHOP 🔒]")
                    text = "${species.displayName.uppercase()} · ${species.roleTag}$lockSuffix"
                    setTextColor(accent)
                    textSize = 12.5f
                    typeface = UiFonts.displayBold
                    letterSpacing = 0.02f
                })
                titleCol.addView(TextView(context).apply {
                    val ventTxt = if (species.canUseVent) GameLocale.tr(" · Schacht-fähig", " · Vent-capable") else ""
                    text = GameLocale.tr(
                        "Basis: Leben ${species.baseHp} · Angriff ${species.baseAttack} · Rüstung ${species.baseArmor} · Reichweite ${species.attackRange}$ventTxt",
                        "Base: Health ${species.baseHp} · Attack ${species.baseAttack} · Armor ${species.baseArmor} · Range ${species.attackRange}$ventTxt"
                    )
                    setTextColor(UiTheme.TEXT_PRIMARY)
                    textSize = 11f
                    typeface = UiFonts.hudSemiBold
                    setPadding(0, 4, 0, 0)
                })
                headerRow.addView(titleCol)
                card.addView(headerRow)

                if (!speciesUnlocked) {
                    card.addView(Button(context).apply {
                        text = GameLocale.tr("Im Shop freischalten →", "Unlock in Shop →")
                        textSize = 11.5f
                        typeface = UiFonts.hudBold
                        isAllCaps = false
                        setTextColor(UiTheme.ACCENT_AMBER)
                        background = UiTheme.panelDrawable(UiTheme.BG_PANEL, UiTheme.ACCENT_AMBER, 2, 10f)
                        setOnClickListener {
                            dialog.dismiss()
                            onOpenShop?.invoke()
                        }
                    })
                    container.addView(card)
                    continue
                }

                // Alpha-Form
                val alphaUnlocked = species in progress.alphaUnlockedSpecies
                card.addView(
                    buildUnlockRow(
                        context = context,
                        title = GameLocale.tr("Alpha-Form (${species.displayName})", "Alpha Stage (${species.displayName})"),
                        desc = GameLocale.tr(
                            "Schaltet die Elite-Alpha-Stufe frei (+3 Leben, +2 Angriff, +1 Kosten).",
                            "Unlocks the elite Alpha stage (+3 Health, +2 Attack, +1 cost)."
                        ),
                        unlocked = alphaUnlocked,
                        cost = ALPHA_COST,
                        canAfford = progress.mutagens >= ALPHA_COST,
                        accent = accent
                    ) {
                        getProgress().unlockAlpha(species, ALPHA_COST)?.let { updated ->
                            onUpdateProgress(updated)
                            rebuildContent()
                        }
                    }
                )

                // Art-spezifische Mutationsknoten
                val speciesNodes = MutationNode.entries.filter { it.species == species }
                for (node in speciesNodes) {
                    val unlocked = node in progress.unlockedMutations
                    card.addView(
                        buildUnlockRow(
                            context = context,
                            title = node.title,
                            desc = node.description,
                            unlocked = unlocked,
                            cost = node.costMutagens,
                            canAfford = progress.mutagens >= node.costMutagens,
                            accent = accent
                        ) {
                            getProgress().unlockMutation(node)?.let { updated ->
                                onUpdateProgress(updated)
                                rebuildContent()
                            }
                        }
                    )
                }

                container.addView(card)
            }
        }

        rebuildContent()

        dialog = AlertDialog.Builder(context)
            .setTitle(GameLocale.tr("Brut-Genetik & Feste Mutations-Bäume", "Brood Genetics & Fixed Mutation Trees"))
            .setView(scroll)
            .setPositiveButton(GameLocale.tr("Schließen", "Close"), null)
            .create()
        dialog.show()
        UiFonts.styleDialog(dialog)
    }

    private fun buildUnlockRow(
        context: Context,
        title: String,
        desc: String,
        unlocked: Boolean,
        cost: Int,
        canAfford: Boolean,
        accent: Int,
        onUnlock: () -> Unit
    ): LinearLayout {
        val row = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(12, 10, 12, 10)
            background = GradientDrawable().apply {
                setColor(UiTheme.BG_PANEL)
                cornerRadius = 10f
                setStroke(1, UiTheme.BORDER_STEEL)
            }
            val lp = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
            lp.topMargin = 8
            layoutParams = lp
        }

        val info = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }
        info.addView(TextView(context).apply {
            text = title
            setTextColor(if (unlocked) UiTheme.ACCENT_ALIEN else Color.WHITE)
            textSize = 13f
            typeface = UiFonts.hudBold
        })
        info.addView(TextView(context).apply {
            text = desc
            setTextColor(UiTheme.TEXT_MUTED)
            textSize = 11.2f
            typeface = UiFonts.body
        })
        row.addView(info)

        val btn = Button(context).apply {
            text = if (unlocked) GameLocale.tr("AKTIV ✓", "ACTIVE ✓") else "$cost ${GameLocale.tr("Mutagene", "Mutagens")}"
            isEnabled = !unlocked && canAfford
            isAllCaps = false
            textSize = 10.2f
            typeface = UiFonts.hudBold
            setTextColor(if (unlocked) Color.parseColor("#07150C") else Color.WHITE)
            setPadding(14, 10, 14, 10)
            background = GradientDrawable().apply {
                cornerRadius = 10f
                when {
                    unlocked -> setColor(UiTheme.ACCENT_ALIEN)
                    canAfford -> {
                        setColor(Color.parseColor("#1D2A38"))
                        setStroke(2, accent)
                    }
                    else -> {
                        setColor(Color.parseColor("#171C23"))
                        setStroke(1, Color.parseColor("#2E3845"))
                    }
                }
            }
            val lp = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
            )
            lp.leftMargin = 10
            layoutParams = lp
            setOnClickListener { onUnlock() }
        }
        row.addView(btn)
        return row
    }
}
