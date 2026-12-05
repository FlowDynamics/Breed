package com.reeware.android.breed.render

import android.graphics.*
import com.reeware.android.breed.engine.GridPos
import com.reeware.android.breed.engine.PlanetTheme
import kotlin.math.sin

/**
 * Renders deep-space starfields and slowly rotating, turbulent eerie 3D ringed planets
 * (built from Meshy 4K PBR .glb models + Blender 4.4 storm-turbulence loops)
 * visible through spaceship viewport windows and behind the tactical sector map.
 */
object PlanetBackdrop {

    private val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val starPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
    private val ringPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val srcRect = Rect()
    private val dstRect = RectF()
    private val planetPaint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)

    fun planetKey(theme: PlanetTheme): String = when (theme) {
        PlanetTheme.ACHERON_ASH -> "planet_acheron_ash"
        PlanetTheme.KRYON_ICE -> "planet_kryon_ice"
        PlanetTheme.XENO_NEBULA -> "planet_xeno_nebula"
        PlanetTheme.ORBIT_WRECK -> "planet_orbit_wreck"
    }

    fun drawMiniWindowPlanet(
        canvas: Canvas,
        bounds: RectF,
        theme: PlanetTheme,
        isNight: Boolean,
        pos: GridPos,
        timeSec: Float = 0f
    ) {
        bgPaint.shader = null
        bgPaint.color = Color.parseColor("#03050A")
        canvas.drawRect(bounds, bgPaint)

        // Subtle twinkling deterministic stars inside the viewport
        for (i in 0..5) {
            val sx = bounds.left + ((pos.x * 37 + i * 29) % 100) / 100f * bounds.width()
            val sy = bounds.top + ((pos.y * 53 + i * 19) % 100) / 100f * bounds.height()
            val twinkle = 0.65f + 0.35f * sin(timeSec * 1.4f + i * 1.9f + pos.x)
            starPaint.alpha = ((if (isNight) 225 else 150) * twinkle).toInt().coerceIn(40, 240)
            canvas.drawCircle(sx, sy, if (i % 3 == 0) 1.7f else 1.1f, starPaint)
        }

        // Offset planet curve so windows look out onto an enormous orbiting turbulent ringed world
        val radius = bounds.width() * 0.54f
        val px = bounds.right - bounds.width() * 0.24f
        val py = bounds.bottom - bounds.height() * 0.16f
        val phaseOffset = (pos.x * 0.07f + pos.y * 0.03f)
        drawPlanetDisc(canvas, px, py, radius, theme, isNight, timeSec + phaseOffset * 20f, isWindow = true)
    }

    fun drawPlanetDisc(
        canvas: Canvas,
        cx: Float,
        cy: Float,
        radius: Float,
        theme: PlanetTheme,
        isNight: Boolean,
        timeSec: Float = 0f,
        isWindow: Boolean = false
    ) {
        val key = planetKey(theme)
        val sheet = AssetSpriteBank.getPlanetSheet(key)
        if (sheet != null) {
            // 4x4 grid of 4:3 frames where the planet sphere spans ~46% of cell height & Saturn rings span ~92% of cell width
            val boxH = radius * (if (isWindow) 3.7f else 3.9f)
            val boxW = boxH * (4f / 3f)
            dstRect.set(cx - boxW * 0.5f, cy - boxH * 0.5f, cx + boxW * 0.5f, cy + boxH * 0.5f)

            val periodSec = when (theme) {
                PlanetTheme.ACHERON_ASH -> 26f
                PlanetTheme.KRYON_ICE -> 32f
                PlanetTheme.XENO_NEBULA -> 24f
                PlanetTheme.ORBIT_WRECK -> 36f
            }
            val phase01 = (timeSec / periodSec)
            val baseAlpha = if (isNight) (if (isWindow) 215 else 210) else 248

            // Faint haunting atmospheric aura behind the rotating 3D ringed world
            val auraColor = when (theme) {
                PlanetTheme.ACHERON_ASH -> Color.argb(if (isNight) 26 else 42, 225, 68, 34)
                PlanetTheme.KRYON_ICE -> Color.argb(if (isNight) 24 else 40, 82, 200, 240)
                PlanetTheme.XENO_NEBULA -> Color.argb(if (isNight) 26 else 42, 175, 78, 255)
                PlanetTheme.ORBIT_WRECK -> Color.argb(if (isNight) 22 else 36, 195, 148, 72)
            }
            bgPaint.shader = null
            bgPaint.color = auraColor
            canvas.drawCircle(cx, cy, radius * 1.16f, bgPaint)

            AssetSpriteBank.drawAnimatedPlanet(
                canvas = canvas,
                planetKey = key,
                phase01 = phase01,
                dst = dstRect,
                srcWork = srcRect,
                cols = 4,
                rows = 4,
                alpha = baseAlpha,
                paint = planetPaint
            )
            return
        }

        // Procedural fallback if WebP sheet is absent
        val (litColor, midColor, darkColor, rimColor) = when (theme) {
            PlanetTheme.ACHERON_ASH -> Quad(
                Color.parseColor("#D96236"),
                Color.parseColor("#6E281B"),
                Color.parseColor("#180C10"),
                Color.argb(120, 255, 110, 50)
            )
            PlanetTheme.KRYON_ICE -> Quad(
                Color.parseColor("#88E5FF"),
                Color.parseColor("#2A6F99"),
                Color.parseColor("#0A1A2E"),
                Color.argb(130, 140, 235, 255)
            )
            PlanetTheme.XENO_NEBULA -> Quad(
                Color.parseColor("#D17CFF"),
                Color.parseColor("#5D248A"),
                Color.parseColor("#130824"),
                Color.argb(120, 210, 120, 255)
            )
            PlanetTheme.ORBIT_WRECK -> Quad(
                Color.parseColor("#DFB16B"),
                Color.parseColor("#6E502A"),
                Color.parseColor("#1C150E"),
                Color.argb(100, 235, 190, 100)
            )
        }

        bgPaint.shader = null
        bgPaint.color = rimColor
        canvas.drawCircle(cx, cy, radius * 1.08f, bgPaint)

        val lightOffset = if (isNight) -radius * 0.62f else -radius * 0.28f
        val effectiveLit = if (isNight) midColor else litColor
        bgPaint.shader = RadialGradient(
            cx + lightOffset,
            cy - radius * 0.3f,
            radius * 1.45f,
            intArrayOf(effectiveLit, midColor, darkColor),
            floatArrayOf(0.05f, 0.55f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawCircle(cx, cy, radius, bgPaint)
        bgPaint.shader = null

        if (theme == PlanetTheme.KRYON_ICE || theme == PlanetTheme.XENO_NEBULA) {
            ringPaint.color = Color.argb(if (isNight) 70 else 120, 180, 240, 255)
            ringPaint.strokeWidth = (radius * 0.08f).coerceAtLeast(2f)
            canvas.save()
            canvas.rotate(-22f, cx, cy)
            canvas.drawOval(cx - radius * 1.45f, cy - radius * 0.28f, cx + radius * 1.45f, cy + radius * 0.28f, ringPaint)
            canvas.restore()
        }
    }

    private data class Quad(val a: Int, val b: Int, val c: Int, val d: Int)
}
