package com.reeware.android.breed.render

import android.graphics.*
import com.reeware.android.breed.engine.GameLocale
import com.reeware.android.breed.engine.PlanetTheme
import com.reeware.android.breed.engine.TileCell
import com.reeware.android.breed.engine.TileType
import kotlin.math.cos
import kotlin.math.sin

/**
 * Düstere biomechanische Farbpalette und Kachel-Renderer inspiriert von
 * Alien / Alien Breed (kalte Stahlkorridore, organische Rippen, Schatten)
 * kombiniert mit StarCraft-Taktik-Lesbarkeit.
 */
class BiomechTheme {

    val voidBg = Color.parseColor("#030508")
    val hullSteel = Color.parseColor("#11161E")
    val ribHighlight = Color.parseColor("#2E3B4B")
    val ribShadow = Color.parseColor("#05080C")
    val floorBase = Color.parseColor("#0A0F16")
    val floorGrate = Color.parseColor("#16202C")
    val creepBase = Color.parseColor("#210A2B")
    val creepVein = Color.parseColor("#7D249E")
    val creepGlow = Color.parseColor("#39FF88")
    val hudBorder = Color.parseColor("#264154")
    val nightTint = Color.argb(132, 2, 8, 22)
    val darkTileTint = Color.argb(176, 2, 4, 10)

    companion object {
        // Bitmaske für nahtloses 2.5D-Wand-Auto-Tiling (N/E/S/W + Diagonalen)
        const val MASK_N = 1
        const val MASK_E = 2
        const val MASK_S = 4
        const val MASK_W = 8
        const val MASK_NE = 16
        const val MASK_SE = 32
        const val MASK_SW = 64
        const val MASK_NW = 128
    }

    val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        typeface = UiFonts.hudBold
        textAlign = Paint.Align.CENTER
    }

    private val workRect = RectF()
    private val subRect = RectF()
    private val workPath = Path()
    private val srcRect = Rect()

    fun drawTile(
        canvas: Canvas,
        cell: TileCell,
        rect: RectF,
        planetTheme: PlanetTheme,
        isNight: Boolean,
        pulsePhase: Float,
        highlightDeployable: Boolean,
        wallMask: Int = 0
    ) {
        textPaint.typeface = UiFonts.hudBold
        val cx = rect.centerX()
        val cy = rect.centerY()
        val w = rect.width()
        val h = rect.height()

        when (cell.type) {
            TileType.WALL -> drawSeamless3dWall(canvas, rect, wallMask)

            TileType.WINDOW -> {
                // Bullauge sitzt räumlich eingelassen in der durchgehenden 2.5D-Außenwand
                drawSeamless3dWall(canvas, rect, wallMask)
                val hasS = (wallMask and MASK_S) != 0
                val bottomPad = if (hasS) h * 0.11f else h * 0.29f
                workRect.set(rect.left + w * 0.10f, rect.top + h * 0.10f, rect.right - w * 0.10f, rect.bottom - bottomPad)
                canvas.save()
                canvas.clipRect(workRect)
                PlanetBackdrop.drawMiniWindowPlanet(canvas, workRect, planetTheme, isNight, cell.pos, pulsePhase)
                canvas.restore()

                // Tief eingelassener Panzer-Bullaugenrahmen + innerer Schatten + kalter Glasreflex
                strokePaint.color = Color.argb(185, 2, 5, 10)
                strokePaint.strokeWidth = w * 0.08f
                canvas.drawRect(workRect, strokePaint)
                strokePaint.color = Color.parseColor("#54728A")
                strokePaint.strokeWidth = w * 0.042f
                canvas.drawRect(workRect, strokePaint)
                strokePaint.color = Color.argb(65, 185, 235, 255)
                strokePaint.strokeWidth = w * 0.032f
                canvas.drawLine(workRect.left + w * 0.10f, workRect.top + workRect.height() * 0.34f, workRect.left + w * 0.36f, workRect.top + workRect.height() * 0.08f, strokePaint)
            }

            TileType.FLOOR, TileType.CREEP, TileType.ENTRY, TileType.EXIT, TileType.VENT, TileType.CONSOLE, TileType.ACID_BARREL, TileType.DOOR -> {
                drawBaseFloorGrate(canvas, rect, cell.pos.x, cell.pos.y)
                if (cell.type == TileType.CREEP) {
                    drawCreepOverlay(canvas, rect, pulsePhase, cell.pos.x + cell.pos.y * 3)
                }
                if (cell.acidPoolRounds > 0) {
                    drawAcidPool(canvas, cx, cy, w, pulsePhase)
                }

                // Weiche räumliche Wand-Schlagschatten & Ambient Occlusion auf dem tiefer liegenden Deckboden
                drawFloorWallShadows(canvas, rect, wallMask)

                when (cell.type) {
                    TileType.VENT -> drawVent(canvas, rect, cell.linkId, pulsePhase)
                    TileType.CONSOLE -> drawConsole(canvas, rect, cell.linkId, pulsePhase)
                    TileType.ACID_BARREL -> if (cell.barrelIntact) drawBarrel(canvas, rect, pulsePhase)
                    TileType.DOOR -> drawDoor(canvas, rect, cell.doorOpen, cell.linkId)
                    TileType.ENTRY -> drawAirlockMarker(canvas, rect, GameLocale.tr("START", "ENTRY"), Color.parseColor("#FF8C24"))
                    TileType.EXIT -> drawAirlockMarker(canvas, rect, GameLocale.tr("ZIEL", "EXIT"), Color.parseColor("#FF2E4C"))
                    else -> Unit
                }
            }
        }

        // Schatten- / Nacht-Abdunklung (stärkere Spannung in der Dunkelheit)
        if (cell.type != TileType.WALL && cell.type != TileType.WINDOW) {
            if (cell.lightOff) {
                fillPaint.color = darkTileTint
                canvas.drawRect(rect, fillPaint)
            } else if (isNight) {
                fillPaint.color = nightTint
                canvas.drawRect(rect, fillPaint)
            }
        }

        // Organisches grünes Pulsieren auf gültigen Startfeldern im Setz-Modus
        if (highlightDeployable && cell.allowsAlienPlacement()) {
            val alpha = (95 + (sin(pulsePhase * 4.2f) * 75f).toInt()).coerceIn(45, 215)
            strokePaint.color = Color.argb(alpha, 57, 255, 136)
            strokePaint.strokeWidth = w * 0.06f
            workRect.set(rect.left + w * 0.06f, rect.top + h * 0.06f, rect.right - w * 0.06f, rect.bottom - h * 0.06f)
            canvas.drawRoundRect(workRect, w * 0.1f, w * 0.1f, strokePaint)
        }
    }

    /**
     * Zeichnet eine nahtlos in Nachbarwände übergehende, räumlich erhabene 2.5D-Alien-Korridorwand:
     * - Keine Trennlinien zwischen direkt angrenzenden Wandkacheln (leichte 0.8px Überlappung)
     * - Offene Südkante erhält eine abfallende, schattierte vertikale 3D-Schott-Fassade (`tile_wall_front`)
     * - Abgeschrägte Licht-/Schatten-Fasen & kaltes Stahl-Rimlight nur an echten Außenkanten zum Raum
     * - Innere Eck-Fasen an L-/T-Verbindungen für monolithische Raumtiefe von oben
     */
    private fun drawSeamless3dWall(canvas: Canvas, rect: RectF, wallMask: Int) {
        val w = rect.width()
        val h = rect.height()
        val hasN = (wallMask and MASK_N) != 0
        val hasE = (wallMask and MASK_E) != 0
        val hasS = (wallMask and MASK_S) != 0
        val hasW = (wallMask and MASK_W) != 0

        // 0.8px Überlappung an verbundenen Kanten verhindert Subpixel-Blitzer zwischen Nachbarwänden
        val ovL = if (hasW) 0.9f else 0f
        val ovR = if (hasE) 0.9f else 0f
        val ovT = if (hasN) 0.9f else 0f
        val ovB = if (hasS) 0.9f else 0f

        val frontH = if (hasS) 0f else h * 0.25f
        val capBottom = rect.bottom - frontH + ovB

        // 1. Erhabene Oberseite (nahtlose Meshy H.R.-Giger-Textur)
        workRect.set(rect.left - ovL, rect.top - ovT, rect.right + ovR, capBottom)
        val topBmp = AssetSpriteBank.getTile("tile_wall_top") ?: AssetSpriteBank.getTile("tile_wall")
        if (topBmp != null) {
            val cropRatio = if (hasS) 1.0f else 0.75f
            srcRect.set(0, 0, topBmp.width, (topBmp.height * cropRatio).toInt().coerceAtLeast(1))
            canvas.drawBitmap(topBmp, srcRect, workRect, null)
        } else {
            fillPaint.color = hullSteel
            canvas.drawRect(workRect, fillPaint)
        }

        // Dezentes plastisches Dach-Gefälle von oben-links (heller) nach unten-rechts
        fillPaint.color = Color.argb(18, 170, 225, 255)
        canvas.drawRect(rect.left - ovL, rect.top - ovT, rect.right + ovR, rect.top + h * 0.22f, fillPaint)

        // 2. Seitliche 3D-Abschrägungen (nur an offenen Kanten zum Korridor!)
        val bevelW = (w * 0.11f).coerceAtLeast(3.5f)
        val bevelH = (h * 0.10f).coerceAtLeast(3.0f)

        if (!hasN) {
            // Helle obere Kante fängt kaltes Deckenlicht
            fillPaint.color = Color.argb(92, 130, 185, 215)
            canvas.drawRect(rect.left, rect.top, rect.right, rect.top + bevelH, fillPaint)
            fillPaint.color = Color.argb(200, 170, 224, 248)
            canvas.drawRect(rect.left, rect.top, rect.right, rect.top + 2.2f, fillPaint)
        }
        if (!hasW) {
            // Linke Seitenfase: leicht beleuchtet (Lichtquelle oben links)
            fillPaint.color = Color.argb(66, 110, 170, 200)
            canvas.drawRect(rect.left, rect.top, rect.left + bevelW, capBottom, fillPaint)
            fillPaint.color = Color.argb(185, 148, 208, 235)
            canvas.drawRect(rect.left, rect.top, rect.left + 2.2f, capBottom, fillPaint)
        }
        if (!hasE) {
            // Rechte Seitenfase: steil abfallend im Schatten -> starker 3D-Block-Effekt!
            fillPaint.color = Color.argb(128, 3, 7, 13)
            canvas.drawRect(rect.right - bevelW, rect.top, rect.right, capBottom, fillPaint)
            fillPaint.color = Color.argb(215, 2, 4, 9)
            canvas.drawRect(rect.right - 2.4f, rect.top, rect.right, rect.bottom, fillPaint)
        }

        // 3. Vertikale 2.5D-Südfassade (fällt sichtbar auf den tiefer liegenden Metallboden ab!)
        if (!hasS) {
            subRect.set(rect.left - ovL, capBottom - 0.6f, rect.right + ovR, rect.bottom + 0.5f)
            if (!AssetSpriteBank.drawTile(canvas, "tile_wall_front", subRect, srcRect)) {
                fillPaint.color = Color.parseColor("#0B1118")
                canvas.drawRect(subRect, fillPaint)
            }
            // Schatten-Akzente links/rechts an den Ecken der Südfassade
            if (!hasW) {
                fillPaint.color = Color.argb(72, 120, 175, 205)
                canvas.drawRect(rect.left, capBottom, rect.left + 2.4f, rect.bottom, fillPaint)
            }
            if (!hasE) {
                fillPaint.color = Color.argb(165, 2, 5, 10)
                canvas.drawRect(rect.right - bevelW, capBottom, rect.right, rect.bottom, fillPaint)
            }
            // Markante metallische Oberkante (Gesims / Cornice) zwischen Dach & vertikaler Wand
            fillPaint.color = Color.argb(215, 124, 184, 214)
            canvas.drawRect(rect.left - ovL, capBottom - 2.6f, rect.right + ovR, capBottom, fillPaint)
            fillPaint.color = Color.argb(170, 2, 5, 10)
            canvas.drawRect(rect.left - ovL, capBottom, rect.right + ovR, capBottom + 2.2f, fillPaint)
            // Harte dunkle Boden-Kontaktfuge unten
            fillPaint.color = Color.argb(235, 1, 3, 7)
            canvas.drawRect(rect.left - ovL, rect.bottom - 2.8f, rect.right + ovR, rect.bottom + 0.5f, fillPaint)
        }

        // 4. Konkave Innenecken (z. B. L-/T-Wandübergänge sauber plastisch abgesetzt)
        val cSz = bevelW * 0.95f
        if (hasN && hasW && (wallMask and MASK_NW) == 0) {
            fillPaint.color = Color.argb(165, 155, 214, 240)
            canvas.drawRect(rect.left, rect.top, rect.left + cSz * 0.55f, rect.top + cSz * 0.55f, fillPaint)
        }
        if (hasN && hasE && (wallMask and MASK_NE) == 0) {
            fillPaint.color = Color.argb(150, 3, 6, 12)
            canvas.drawRect(rect.right - cSz, rect.top, rect.right, rect.top + cSz, fillPaint)
        }
        if (hasS && hasE && (wallMask and MASK_SE) == 0) {
            fillPaint.color = Color.argb(180, 2, 5, 10)
            canvas.drawRect(rect.right - cSz, rect.bottom - cSz, rect.right, rect.bottom, fillPaint)
        }
        if (hasS && hasW && (wallMask and MASK_SW) == 0) {
            fillPaint.color = Color.argb(150, 120, 180, 210)
            canvas.drawRect(rect.left, rect.bottom - cSz * 0.6f, rect.left + cSz * 0.6f, rect.bottom, fillPaint)
        }
    }

    /**
     * Zeichnet weiche mehrstufige Schlagschatten & Ambient Occlusion (allokationsfrei, ohne Shader!)
     * von erhabenen Nachbarwänden auf den tiefer liegenden Metallgitter-Deckboden.
     */
    private fun drawFloorWallShadows(canvas: Canvas, rect: RectF, wallMask: Int) {
        if (wallMask == 0) return
        val w = rect.width()
        val h = rect.height()
        val hasN = (wallMask and MASK_N) != 0
        val hasE = (wallMask and MASK_E) != 0
        val hasS = (wallMask and MASK_S) != 0
        val hasW = (wallMask and MASK_W) != 0

        // Starker Schlagschatten unterhalb einer nördlichen Wand (erzeugt sofortige Tiefenwirkung!)
        if (hasN) {
            fillPaint.color = Color.argb(155, 1, 3, 7)
            canvas.drawRect(rect.left, rect.top, rect.right, rect.top + h * 0.08f, fillPaint)
            fillPaint.color = Color.argb(105, 1, 3, 8)
            canvas.drawRect(rect.left, rect.top + h * 0.08f, rect.right, rect.top + h * 0.18f, fillPaint)
            fillPaint.color = Color.argb(54, 1, 4, 9)
            canvas.drawRect(rect.left, rect.top + h * 0.18f, rect.right, rect.top + h * 0.30f, fillPaint)
            fillPaint.color = Color.argb(22, 1, 4, 9)
            canvas.drawRect(rect.left, rect.top + h * 0.30f, rect.right, rect.top + h * 0.40f, fillPaint)
        }
        // Gerichteter Schatten rechts von einer westlichen Wand (Licht von oben links)
        if (hasW) {
            fillPaint.color = Color.argb(122, 1, 3, 7)
            canvas.drawRect(rect.left, rect.top, rect.left + w * 0.07f, rect.bottom, fillPaint)
            fillPaint.color = Color.argb(72, 1, 3, 8)
            canvas.drawRect(rect.left + w * 0.07f, rect.top, rect.left + w * 0.16f, rect.bottom, fillPaint)
            fillPaint.color = Color.argb(30, 1, 4, 9)
            canvas.drawRect(rect.left + w * 0.16f, rect.top, rect.left + w * 0.26f, rect.bottom, fillPaint)
        }
        // Dezente Kontakt-AO an südlichen und östlichen Wandfüßen
        if (hasS) {
            fillPaint.color = Color.argb(82, 1, 3, 7)
            canvas.drawRect(rect.left, rect.bottom - h * 0.08f, rect.right, rect.bottom, fillPaint)
            fillPaint.color = Color.argb(34, 1, 3, 8)
            canvas.drawRect(rect.left, rect.bottom - h * 0.16f, rect.right, rect.bottom - h * 0.08f, fillPaint)
        }
        if (hasE) {
            fillPaint.color = Color.argb(76, 1, 3, 7)
            canvas.drawRect(rect.right - w * 0.07f, rect.top, rect.right, rect.bottom, fillPaint)
            fillPaint.color = Color.argb(28, 1, 3, 8)
            canvas.drawRect(rect.right - w * 0.14f, rect.top, rect.right - w * 0.07f, rect.bottom, fillPaint)
        }
        // Weicher Außenecken-Schatten diagonal von NW
        if (!hasN && !hasW && (wallMask and MASK_NW) != 0) {
            fillPaint.color = Color.argb(80, 1, 3, 7)
            canvas.drawRect(rect.left, rect.top, rect.left + w * 0.14f, rect.top + h * 0.16f, fillPaint)
            fillPaint.color = Color.argb(32, 1, 4, 9)
            canvas.drawRect(rect.left, rect.top, rect.left + w * 0.24f, rect.top + h * 0.26f, fillPaint)
        }
    }

    private fun drawBaseFloorGrate(canvas: Canvas, rect: RectF, gx: Int, gy: Int) {
        if (AssetSpriteBank.drawTile(canvas, "tile_floor", rect, srcRect)) {
            if ((gx + gy) % 2 != 0) {
                fillPaint.color = Color.argb(24, 0, 0, 0)
                canvas.drawRect(rect, fillPaint)
            }
            return
        }
        // Leicht variierende dunkle Metallplatten für räumliche Tiefe (Fallback)
        val alt = (gx + gy) % 2 == 0
        fillPaint.color = if (alt) floorBase else Color.parseColor("#0D131C")
        canvas.drawRect(rect, fillPaint)

        val w = rect.width()
        val h = rect.height()
        strokePaint.color = floorGrate
        strokePaint.strokeWidth = 1.4f
        canvas.drawRect(rect, strokePaint)

        canvas.drawLine(rect.left + w * 0.22f, rect.top + h * 0.20f, rect.right - w * 0.22f, rect.top + h * 0.20f, strokePaint)
        canvas.drawLine(rect.left + w * 0.22f, rect.bottom - h * 0.20f, rect.right - w * 0.22f, rect.bottom - h * 0.20f, strokePaint)

        fillPaint.color = Color.parseColor("#1D2835")
        val rivet = (w * 0.028f).coerceAtLeast(1.5f)
        canvas.drawCircle(rect.left + w * 0.11f, rect.top + h * 0.11f, rivet, fillPaint)
        canvas.drawCircle(rect.right - w * 0.11f, rect.bottom - h * 0.11f, rivet, fillPaint)
    }

    private fun drawCreepOverlay(canvas: Canvas, rect: RectF, pulsePhase: Float, seed: Int) {
        val cx = rect.centerX()
        val cy = rect.centerY()
        val w = rect.width()
        if (AssetSpriteBank.drawTile(canvas, "tile_creep", rect, srcRect)) {
            val glowA = (22 + (sin(pulsePhase * 2.4f + seed * 0.7f) * 16f).toInt()).coerceIn(8, 46)
            fillPaint.color = Color.argb(glowA, 82, 255, 148)
            canvas.drawCircle(cx, cy, w * 0.30f, fillPaint)
            return
        }
        fillPaint.color = creepBase
        workRect.set(rect.left + w * 0.04f, rect.top + w * 0.04f, rect.right - w * 0.04f, rect.bottom - w * 0.04f)
        canvas.drawRoundRect(workRect, w * 0.24f, w * 0.24f, fillPaint)

        val pulse = 0.84f + 0.16f * sin(pulsePhase * 2.4f + seed * 0.7f)
        strokePaint.color = creepVein
        strokePaint.strokeWidth = w * 0.048f
        canvas.drawCircle(cx, cy, w * 0.24f * pulse, strokePaint)
        strokePaint.color = Color.argb(125, 145, 50, 185)
        strokePaint.strokeWidth = w * 0.028f
        canvas.drawLine(cx - w * 0.34f, cy - w * 0.12f, cx + w * 0.28f, cy + w * 0.18f, strokePaint)
        canvas.drawLine(cx + w * 0.25f, cy - w * 0.30f, cx - w * 0.18f, cy + w * 0.32f, strokePaint)

        fillPaint.color = Color.argb(110, 175, 80, 220)
        canvas.drawCircle(cx - w * 0.12f, cy + w * 0.08f, w * 0.065f * pulse, fillPaint)
        fillPaint.color = Color.argb(85, 57, 255, 136)
        canvas.drawCircle(cx + w * 0.14f, cy - w * 0.11f, w * 0.045f, fillPaint)
    }

    private fun drawAcidPool(canvas: Canvas, cx: Float, cy: Float, w: Float, pulsePhase: Float) {
        val r = w * (0.31f + 0.04f * sin(pulsePhase * 5f))
        fillPaint.color = Color.argb(115, 76, 255, 65)
        canvas.drawCircle(cx, cy, r, fillPaint)
        // Blubbernde Säureblasen
        fillPaint.color = Color.argb(180, 180, 255, 120)
        val b1x = cx + cos(pulsePhase * 3.1f) * w * 0.13f
        val b1y = cy + sin(pulsePhase * 2.7f) * w * 0.11f
        canvas.drawCircle(b1x, b1y, w * 0.045f, fillPaint)
        canvas.drawCircle(cx - w * 0.10f, cy + w * 0.09f, w * 0.032f, fillPaint)
    }

    private fun drawVent(canvas: Canvas, rect: RectF, linkId: Int, pulsePhase: Float) {
        val w = rect.width()
        val h = rect.height()
        workRect.set(rect.left + w * 0.14f, rect.top + h * 0.14f, rect.right - w * 0.14f, rect.bottom - h * 0.14f)
        fillPaint.color = Color.parseColor("#04060A")
        canvas.drawRoundRect(workRect, w * 0.08f, w * 0.08f, fillPaint)
        val rimAlpha = (160 + (sin(pulsePhase * 3f) * 55f).toInt()).coerceIn(110, 240)
        strokePaint.color = Color.argb(rimAlpha, 59, 232, 255)
        strokePaint.strokeWidth = w * 0.04f
        canvas.drawRoundRect(workRect, w * 0.08f, w * 0.08f, strokePaint)

        strokePaint.color = Color.parseColor("#2A384A")
        strokePaint.strokeWidth = w * 0.04f
        for (i in 1..3) {
            val ly = workRect.top + workRect.height() * (i / 4f)
            canvas.drawLine(workRect.left + w * 0.06f, ly, workRect.right - w * 0.06f, ly, strokePaint)
        }
        textPaint.color = Color.parseColor("#3BE8FF")
        textPaint.textSize = w * 0.24f
        canvas.drawText("V$linkId", rect.centerX(), rect.bottom - h * 0.04f, textPaint)
    }

    private fun drawConsole(canvas: Canvas, rect: RectF, linkId: Int, pulsePhase: Float) {
        val w = rect.width()
        val h = rect.height()
        workRect.set(rect.left + w * 0.18f, rect.top + h * 0.18f, rect.right - w * 0.18f, rect.bottom - h * 0.18f)
        fillPaint.color = Color.parseColor("#111D29")
        canvas.drawRoundRect(workRect, w * 0.1f, w * 0.1f, fillPaint)
        val glow = (175 + (sin(pulsePhase * 4.5f) * 65f).toInt()).coerceIn(120, 255)
        strokePaint.color = Color.argb(glow, 57, 255, 136)
        strokePaint.strokeWidth = w * 0.048f
        canvas.drawRoundRect(workRect, w * 0.1f, w * 0.1f, strokePaint)

        // Bewegter Monitor-Scanbalken
        val scanY = workRect.top + ((pulsePhase * 0.35f) % 1f) * workRect.height()
        strokePaint.color = Color.argb(90, 57, 255, 136)
        strokePaint.strokeWidth = 2f
        canvas.drawLine(workRect.left + 3f, scanY, workRect.right - 3f, scanY, strokePaint)

        textPaint.color = Color.parseColor("#39FF88")
        textPaint.textSize = w * 0.27f
        canvas.drawText("C$linkId", rect.centerX(), rect.centerY() + textPaint.textSize * 0.36f, textPaint)
    }

    private fun drawBarrel(canvas: Canvas, rect: RectF, pulsePhase: Float) {
        val cx = rect.centerX()
        val cy = rect.centerY()
        val r = rect.width() * 0.31f
        // Subtiles giftgrünes Warn-Leuchten
        val aura = (42 + (sin(pulsePhase * 3.8f) * 28f).toInt()).coerceIn(18, 86)
        fillPaint.color = Color.argb(aura, 102, 255, 85)
        canvas.drawCircle(cx, cy, r * 1.38f, fillPaint)

        if (AssetSpriteBank.drawTile(canvas, "tile_barrel", rect, srcRect)) {
            return
        }

        fillPaint.color = Color.parseColor("#17381B")
        canvas.drawCircle(cx, cy, r, fillPaint)
        strokePaint.color = Color.parseColor("#66FF66")
        strokePaint.strokeWidth = rect.width() * 0.055f
        canvas.drawCircle(cx, cy, r, strokePaint)
        textPaint.color = Color.parseColor("#D8FF9C")
        textPaint.textSize = rect.width() * 0.28f
        canvas.drawText("☢", cx, cy + textPaint.textSize * 0.35f, textPaint)
    }

    private fun drawDoor(canvas: Canvas, rect: RectF, open: Boolean, linkId: Int) {
        val w = rect.width()
        val h = rect.height()
        if (open) {
            fillPaint.color = Color.parseColor("#232F3E")
            canvas.drawRect(rect.left, rect.top, rect.left + w * 0.16f, rect.bottom, fillPaint)
            canvas.drawRect(rect.right - w * 0.16f, rect.top, rect.right, rect.bottom, fillPaint)
            strokePaint.color = Color.parseColor("#39FF88")
            strokePaint.strokeWidth = w * 0.04f
            canvas.drawLine(rect.left + w * 0.18f, rect.centerY(), rect.right - w * 0.18f, rect.centerY(), strokePaint)
        } else {
            if (AssetSpriteBank.drawTile(canvas, "tile_barrier", rect, srcRect)) {
                if (linkId > 0) {
                    textPaint.color = Color.parseColor("#FFD180")
                    textPaint.textSize = w * 0.21f
                    canvas.drawText("S$linkId", rect.centerX(), rect.bottom - h * 0.05f, textPaint)
                }
                return
            }
            workRect.set(rect.left + w * 0.05f, rect.top + h * 0.14f, rect.right - w * 0.05f, rect.bottom - h * 0.14f)
            fillPaint.color = Color.parseColor("#341E22")
            canvas.drawRect(workRect, fillPaint)
            strokePaint.color = Color.parseColor("#FF4252")
            strokePaint.strokeWidth = w * 0.05f
            canvas.drawRect(workRect, strokePaint)
            canvas.drawLine(rect.centerX(), workRect.top, rect.centerX(), workRect.bottom, strokePaint)
            textPaint.color = Color.parseColor("#FF8A80")
            textPaint.textSize = w * 0.22f
            canvas.drawText("S$linkId", rect.centerX(), rect.bottom - h * 0.04f, textPaint)
        }
    }

    private fun drawAirlockMarker(canvas: Canvas, rect: RectF, label: String, color: Int) {
        val w = rect.width()
        fillPaint.color = Color.argb(36, Color.red(color), Color.green(color), Color.blue(color))
        workRect.set(rect.left + w * 0.07f, rect.top + w * 0.07f, rect.right - w * 0.07f, rect.bottom - w * 0.07f)
        canvas.drawRect(workRect, fillPaint)
        strokePaint.color = color
        strokePaint.strokeWidth = w * 0.05f
        canvas.drawRect(workRect, strokePaint)
        textPaint.color = color
        textPaint.textSize = if (label.length >= 5) w * 0.20f else w * 0.24f
        canvas.drawText(label, rect.centerX(), rect.centerY() + textPaint.textSize * 0.35f, textPaint)
    }
}
