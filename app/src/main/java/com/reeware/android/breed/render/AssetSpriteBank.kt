package com.reeware.android.breed.render

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Rect
import android.graphics.RectF
import com.reeware.android.breed.engine.AlienSpecies
import com.reeware.android.breed.engine.FlowGuardType
import com.reeware.android.breed.engine.HumanType
import com.reeware.android.breed.engine.PlanetTheme
import java.util.concurrent.ConcurrentHashMap

/**
 * Zentrale, speicherschonende Asset-Bank für alle aus echten Meshy-3D-Modellen (4K PBR)
 * in Blender 4.4 gerenderten 3D-Spritesheets (idle / walk / attack / death),
 * frontalen 3D-Alien-Porträts (schauen den Spieler direkt an!), biomechanischen
 * 3D-Wänden/Böden/Props und Raumschiff-Hintergründen.
 *
 * Lädt Bitmaps lazily aus `assets/breed3d/` und stellt allokationsfreie Draw-Helper
 * für 60-FPS-Canvas-Views bereit.
 */
enum class AnimState(val key: String, val frameCount: Int) {
    IDLE("idle", 4),
    WALK("walk", 6),
    ATTACK("attack", 6),
    DEATH("death", 6)
}

object AssetSpriteBank {

    private val spriteCache = ConcurrentHashMap<String, Bitmap>()
    private val portraitCache = ConcurrentHashMap<String, Bitmap>()
    private val tileCache = ConcurrentHashMap<String, Bitmap>()
    private val planetCache = ConcurrentHashMap<String, Bitmap>()
    private val missingKeys = ConcurrentHashMap.newKeySet<String>()

    @Volatile
    private var appContext: Context? = null

    private val bitmapPaint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)

    fun init(context: Context) {
        if (appContext == null) {
            appContext = context.applicationContext
        }
    }

    fun speciesKey(species: AlienSpecies): String = when (species) {
        AlienSpecies.STALKER -> "stalker"
        AlienSpecies.SPITTER -> "spitter"
        AlienSpecies.BRUTE -> "brute"
        AlienSpecies.WEAVER -> "weaver"
        AlienSpecies.PSION -> "psion"
        AlienSpecies.REAPER -> "reaper"
        AlienSpecies.BOMBER -> "bomber"
    }

    fun guardKey(guard: FlowGuardType): String = when (guard) {
        FlowGuardType.MARINE -> "marine"
        FlowGuardType.PYRO -> "pyro"
        FlowGuardType.TANK -> "tank"
        FlowGuardType.TURRET -> "turret"
        FlowGuardType.COMMANDER -> "commander"
    }

    fun humanKey(type: HumanType): String = when (type) {
        HumanType.MARINE -> "marine"
        HumanType.PYRO -> "pyro"
        HumanType.TANK -> "tank"
        HumanType.TURRET -> "turret"
    }

    private fun decodeAsset(path: String): Bitmap? {
        val ctx = appContext ?: return null
        if (missingKeys.contains(path)) return null
        return try {
            ctx.assets.open(path).use { stream ->
                val opts = BitmapFactory.Options().apply {
                    inPreferredConfig = Bitmap.Config.ARGB_8888
                }
                BitmapFactory.decodeStream(stream, null, opts)
            } ?: run {
                missingKeys.add(path)
                null
            }
        } catch (_: Throwable) {
            missingKeys.add(path)
            null
        }
    }

    fun getSpriteStrip(unitKey: String, state: AnimState): Bitmap? {
        val cacheKey = "${unitKey}_${state.key}"
        spriteCache[cacheKey]?.let { return it }
        val bmp = decodeAsset("breed3d/sprites/$cacheKey.webp") ?: return null
        spriteCache[cacheKey] = bmp
        return bmp
    }

    fun getAlienPortrait(species: AlienSpecies): Bitmap? {
        val key = speciesKey(species)
        portraitCache[key]?.let { return it }
        val bmp = decodeAsset("breed3d/portraits/portrait_$key.webp") ?: return null
        portraitCache[key] = bmp
        return bmp
    }

    fun getTile(tileKey: String): Bitmap? {
        tileCache[tileKey]?.let { return it }
        val bmp = decodeAsset("breed3d/tiles/$tileKey.webp") ?: return null
        tileCache[tileKey] = bmp
        return bmp
    }

    fun getBackdrop(theme: PlanetTheme): Bitmap? {
        val key = when (theme) {
            PlanetTheme.KRYON_ICE -> "bg_kryon"
            else -> "bg_nostromo"
        }
        return getTile(key)
    }

    /**
     * Zeichnet einen einzelnen Frame eines horizontalen Spritesheets allokationsfrei.
     * Gibt `true` zurück, falls das 3D-Asset vorhanden war und gezeichnet wurde.
     */
    fun drawSpriteFrame(
        canvas: Canvas,
        unitKey: String,
        state: AnimState,
        frameIndex: Int,
        dst: RectF,
        srcWork: Rect,
        flipHorizontal: Boolean = false,
        alpha: Int = 255,
        paint: Paint = bitmapPaint
    ): Boolean {
        val strip = getSpriteStrip(unitKey, state)
            ?: getSpriteStrip(unitKey, AnimState.IDLE)
            ?: return false
        val frameH = strip.height.coerceAtLeast(1)
        val totalFrames = (strip.width / frameH).coerceAtLeast(1)
        val clamped = ((frameIndex % totalFrames) + totalFrames) % totalFrames
        srcWork.set(clamped * frameH, 0, (clamped + 1) * frameH, frameH)

        val prevAlpha = paint.alpha
        paint.alpha = alpha.coerceIn(0, 255)
        if (flipHorizontal) {
            canvas.save()
            canvas.scale(-1f, 1f, dst.centerX(), dst.centerY())
            canvas.drawBitmap(strip, srcWork, dst, paint)
            canvas.restore()
        } else {
            canvas.drawBitmap(strip, srcWork, dst, paint)
        }
        paint.alpha = prevAlpha
        return true
    }

    /** Zeichnet ein abgerundetes, frontales 3D-Alien-Porträt (schaut den Spieler direkt an!). */
    fun drawRoundedPortrait(
        canvas: Canvas,
        species: AlienSpecies,
        dst: RectF,
        cornerRadius: Float,
        clipPath: Path,
        srcWork: Rect,
        alpha: Int = 255,
        paint: Paint = bitmapPaint
    ): Boolean {
        val bmp = getAlienPortrait(species) ?: return false
        srcWork.set(0, 0, bmp.width, bmp.height)
        clipPath.reset()
        clipPath.addRoundRect(dst, cornerRadius, cornerRadius, Path.Direction.CW)
        val prevAlpha = paint.alpha
        paint.alpha = alpha.coerceIn(0, 255)
        canvas.save()
        canvas.clipPath(clipPath)
        canvas.drawBitmap(bmp, srcWork, dst, paint)
        canvas.restore()
        paint.alpha = prevAlpha
        return true
    }

    /** Zeichnet eine 3D-Kachel (WALL, FLOOR, CREEP, BARREL, BARRIER) in [dst]. */
    fun drawTile(
        canvas: Canvas,
        tileKey: String,
        dst: RectF,
        srcWork: Rect,
        alpha: Int = 255,
        paint: Paint = bitmapPaint
    ): Boolean {
        val bmp = getTile(tileKey) ?: return false
        srcWork.set(0, 0, bmp.width, bmp.height)
        val prevAlpha = paint.alpha
        paint.alpha = alpha.coerceIn(0, 255)
        canvas.drawBitmap(bmp, srcWork, dst, paint)
        paint.alpha = prevAlpha
        return true
    }

    fun getPlanetSheet(planetKey: String): Bitmap? {
        planetCache[planetKey]?.let { return it }
        val bmp = decodeAsset("breed3d/planets/$planetKey.webp") ?: return null
        planetCache[planetKey] = bmp
        return bmp
    }

    /**
     * Zeichnet einen nahtlos interpolierten Frame aus einem 2D-Grid-Planeten-Spritesheet
     * ([cols] × [rows] Frames, max. 2048px GPU-sicher ab Android API 24).
     * Durch weiches Alpha-Crossfade zwischen Frame A und B dreht sich der 3D-Planet
     * samt wabernden Saturn-Sturm-Turbulenzen butterweich mit 60 FPS!
     */
    fun drawAnimatedPlanet(
        canvas: Canvas,
        planetKey: String,
        phase01: Float,
        dst: RectF,
        srcWork: Rect,
        cols: Int = 4,
        rows: Int = 4,
        alpha: Int = 255,
        paint: Paint = bitmapPaint
    ): Boolean {
        val sheet = getPlanetSheet(planetKey) ?: return false
        val total = (cols * rows).coerceAtLeast(1)
        val cellW = (sheet.width / cols).coerceAtLeast(1)
        val cellH = (sheet.height / rows).coerceAtLeast(1)
        val norm = ((phase01 % 1f) + 1f) % 1f
        val fPos = norm * total
        val idxA = fPos.toInt() % total
        val idxB = (idxA + 1) % total
        val frac = fPos - fPos.toInt()
        // Smoothstep-Crossfade für besonders organische Wolken- & Ring-Übergänge
        val blend = frac * frac * (3f - 2f * frac)

        val prevAlpha = paint.alpha
        val baseA = alpha.coerceIn(0, 255)
        if (baseA <= 0) return true

        val colA = idxA % cols
        val rowA = idxA / cols
        srcWork.set(colA * cellW, rowA * cellH, (colA + 1) * cellW, (rowA + 1) * cellH)
        paint.alpha = (baseA * (1f - blend * 0.45f)).toInt().coerceIn(0, 255)
        canvas.drawBitmap(sheet, srcWork, dst, paint)

        if (blend > 0.01f && idxB != idxA) {
            val colB = idxB % cols
            val rowB = idxB / cols
            srcWork.set(colB * cellW, rowB * cellH, (colB + 1) * cellW, (rowB + 1) * cellH)
            paint.alpha = (baseA * blend).toInt().coerceIn(0, 255)
            canvas.drawBitmap(sheet, srcWork, dst, paint)
        }
        paint.alpha = prevAlpha
        return true
    }

    /** Zeichnet den dunklen biomechanischen Raumschiff-Hintergrund im Center-Crop-Modus. */
    fun drawBackdrop(
        canvas: Canvas,
        theme: PlanetTheme,
        viewW: Float,
        viewH: Float,
        srcWork: Rect,
        dstWork: RectF,
        alpha: Int = 255
    ): Boolean {
        val bmp = getBackdrop(theme) ?: return false
        if (viewW <= 0f || viewH <= 0f) return false
        val bmpAspect = bmp.width.toFloat() / bmp.height.toFloat()
        val viewAspect = viewW / viewH
        if (viewAspect > bmpAspect) {
            val cropH = (bmp.width / viewAspect).toInt().coerceAtMost(bmp.height)
            val top = (bmp.height - cropH) / 2
            srcWork.set(0, top, bmp.width, top + cropH)
        } else {
            val cropW = (bmp.height * viewAspect).toInt().coerceAtMost(bmp.width)
            val left = (bmp.width - cropW) / 2
            srcWork.set(left, 0, left + cropW, bmp.height)
        }
        dstWork.set(0f, 0f, viewW, viewH)
        val prevAlpha = bitmapPaint.alpha
        bitmapPaint.alpha = alpha.coerceIn(0, 255)
        canvas.drawBitmap(bmp, srcWork, dstWork, bitmapPaint)
        bitmapPaint.alpha = prevAlpha
        return true
    }

    /** Vorladen im Hintergrund (optional für ruckelfreien ersten Frame). */
    fun preloadAll(context: Context) {
        init(context)
        for (sp in AlienSpecies.entries) {
            getAlienPortrait(sp)
            val k = speciesKey(sp)
            for (st in AnimState.entries) getSpriteStrip(k, st)
        }
        for (g in FlowGuardType.entries) {
            val k = guardKey(g)
            for (st in AnimState.entries) getSpriteStrip(k, st)
        }
        for (t in listOf(
            "tile_floor", "tile_creep", "tile_wall", "tile_wall_top", "tile_wall_front",
            "tile_barrel", "tile_barrier", "bg_nostromo", "bg_kryon"
        )) {
            getTile(t)
        }
        for (p in listOf(
            "planet_splash_saturn", "planet_moon_eerie",
            "planet_acheron_ash", "planet_kryon_ice",
            "planet_xeno_nebula", "planet_orbit_wreck"
        )) {
            getPlanetSheet(p)
        }
    }
}
