import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

WORKSPACE = Path(r"C:\Users\frank.rueckert\Documents\GitHub\Breed\3d_assets")
REFS_DIR = WORKSPACE / "refs"
MODELS_DIR = WORKSPACE / "models"
RIGS_DIR = WORKSPACE / "rigs"
ANIMS_DIR = WORKSPACE / "anims"
MANIFEST_PATH = WORKSPACE / "meshy_manifest.json"

ASSETS = [
    ("alien_stalker",   "alien_stalker.jpg",   "a-pose", "Wet glossy black obsidian biomechanical chitin exoskeleton with subtle violet-purple glowing bioluminescent ribs, neck veins and predator eyes, crisp metallic PBR micro-detail."),
    ("alien_spitter",   "alien_spitter.jpg",   "a-pose", "Dark charcoal-obsidian organic alien chitin with glowing translucent neon acid-green venom sacs on shoulders and glowing green fanged mouth, wet specular PBR detail."),
    ("alien_brute",     "alien_brute.jpg",     "a-pose", "Heavy dark gunmetal-obsidian alien juggernaut armor with weathered bone-stone shoulder plates and glowing molten amber-orange chest fissures and forearm veins, gritty PBR."),
    ("alien_weaver",    "alien_weaver.jpg",    "auto",   "Glossy dark metallic-black biomechanical arachnid carapace with glowing electric cyan-teal eye cluster, fangs and crystalline abdomen spinnerets, wet metallic PBR."),
    ("alien_psion",     "alien_psion.jpg",     "auto",   "Sculpted glossy black obsidian biomechanical crown shell surrounding a translucent glowing neon magenta-pink psychic brain core, glowing pink eyes, dark ribbed tendrils."),
    ("alien_reaper",    "alien_reaper.jpg",    "a-pose", "Glossy wet black obsidian elite alien exoskeleton with glowing crimson-red eyes and chest veins, sharp brushed dark-steel curved forearm scythe blades, PBR."),
    ("alien_bomber",    "alien_bomber.jpg",    "a-pose", "Dark ribbed obsidian biomechanical alien exoskeleton covered in glowing pressurized neon yellow-lime volatile spore sacs across back, shoulders and belly, wet PBR."),
    ("human_marine",    "human_marine.jpg",    "auto",   "Weathered scratched olive-drab and dark gunmetal colonial marine tactical armor, cyan-blue glowing helmet visor, dark matte metallic pulse rifle, realistic military PBR."),
    ("human_pyro",      "human_pyro.jpg",      "auto",   "Heavy scorched dark-steel hazmat exo-armor with orange hazard trim, glowing amber welding visor, brushed steel twin fuel canisters, industrial flamethrower, gritty PBR."),
    ("human_commander", "human_commander.jpg", "auto",   "Elite dark gunmetal, matte white and brass-gold trimmed tactical exo-armor, glowing magenta-rose HUD visor, sleek white-and-gunmetal heavy plasma rifle with pink energy coil."),
    ("human_tank",      "human_tank.jpg",      "auto",   "Weathered dark gunmetal and olive-drab military armored siege tank hull, heavy worn steel treads, yellow-black hazard stripes, glowing amber headlamps, twin dark cannon barrels."),
    ("human_turret",    "human_turret.jpg",    "auto",   "Heavy scratched dark-steel automated military sentry turret with dual rotary barrels, worn ammo drum, glowing red glass optical targeting lens, gritty metal PBR."),
    ("prop_wall",       "prop_wall.jpg",       "auto",   "Dark weathered gunmetal-obsidian industrial bulkhead interwoven with sculpted glossy H.R. Giger biomechanical metal ribs and braided cables, subtle dark-teal glowing vent slit."),
    ("prop_floor",      "prop_floor.jpg",      "auto",   "Heavy beveled weathered charcoal-iron starship deck grating tile revealing dark braided biomechanical pipes and cables underneath, realistic metallic wear PBR."),
    ("prop_barrel",     "prop_barrel.jpg",     "auto",   "Scarred dark-steel industrial containment drum with weathered yellow-black chevron rim, black metal clamping rings and vivid glowing toxic neon acid-green liquid glass windows."),
    ("prop_barrier",    "prop_barrier.jpg",    "auto",   "Heavy weathered dark titanium biomechanical security blast-door with interlocking ribbed shutters, hydraulic pistons and horizontal glowing amber-orange lock light bar."),
]

# 6 core bipedal fighters approved for Meshy auto-rigging + animations (~66 Cr total: 6 * (5 + 3 + 3))
# Action IDs verified live via `meshy animation-catalog list` on 2026-12-05:
# - Aliens: melee slash/double attack + dying backward
# - Humans: shooting inplace (690) + shot and fall backward (183)
RIG_TARGETS = {
    "alien_stalker":   {"height": 2.0, "actions": "92,183"},   # Double Combo Attack, Shot and Fall Backward
    "alien_spitter":   {"height": 1.9, "actions": "4,184"},    # Attack, Shot and Fall Forward
    "alien_brute":     {"height": 2.4, "actions": "214,187"},  # Punch Forward with Both Fists, Knock Down
    "human_marine":    {"height": 1.8, "actions": "690,183"},  # Walk Forward While Shooting_inplace, Shot and Fall Backward
    "human_pyro":      {"height": 1.85,"actions": "690,184"},  # Walk Forward While Shooting_inplace, Shot and Fall Forward
    "human_commander": {"height": 1.85,"actions": "690,185"},  # Walk Forward While Shooting_inplace, Shot and Slow Fall Backward
}

def load_manifest():
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return {"models": {}, "rigs": {}, "anims": {}}

def save_manifest(data):
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(MANIFEST_PATH)

def run_meshy(args, timeout=700):
    # On Windows, meshy is installed as meshy.cmd via npm global
    cmd = ["meshy.cmd"] + args
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    stdout = proc.stdout.strip()
    parsed = None
    if stdout:
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError:
            # Try last JSON object in stdout
            idx = stdout.find("{")
            if idx != -1:
                try:
                    parsed = json.loads(stdout[idx:])
                except Exception:
                    pass
    return proc.returncode, parsed, stdout, proc.stderr.strip()

def check_balance():
    rc, data, _, err = run_meshy(["balance", "--format", "json", "--no-update-check"], timeout=60)
    if rc == 0 and data and data.get("ok"):
        return data["result"]
    return {"error": err}

def submit_model(name, ref_file, pose_mode, tex_prompt, manifest):
    existing = manifest["models"].get(name)
    if existing and existing.get("task_id") and existing.get("status") not in ("SUBMIT_ERROR",):
        print(f"[SKIP SUBMIT] {name} already has task_id={existing['task_id']} status={existing.get('status')}", flush=True)
        return existing["task_id"], None

    ref_path = str(REFS_DIR / ref_file)
    args = [
        "image-to-3d", "create",
        "--image-url", ref_path,
        "--model-type", "standard",
        "--should-texture", "true",
        "--texture-model", "meshy-7",
        "--enable-pbr", "true",
        "--texture-resolution", "4k",
        "--pose-mode", pose_mode,
        "--texture-prompt", tex_prompt,
        "--target-formats", "glb",
        "--async",
        "--format", "json",
        "--no-update-check",
    ]
    print(f"[SUBMIT] image-to-3d {name} (pose={pose_mode})...", flush=True)
    rc, data, out, err = run_meshy(args, timeout=180)
    if rc == 9:
        return None, f"EXIT_9_PLAN_OR_CREDIT: {out or err}"
    if rc != 0 or not data or not data.get("ok"):
        return None, f"rc={rc} out={out[:400]} err={err[:400]}"
    task_id = data["result"]["submission"]["task_id"]
    manifest["models"][name] = {
        "resource": "image-to-3d",
        "task_id": task_id,
        "ref": ref_file,
        "pose_mode": pose_mode,
        "status": "SUBMITTED",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save_manifest(manifest)
    print(f"[ACCEPTED] {name} -> task_id={task_id}", flush=True)
    return task_id, None

def wait_and_download_model(name, task_id):
    out_dir = MODELS_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    # Resume wait up to 2 x 600s if busy
    final_data = None
    for attempt in range(3):
        rc, data, out, err = run_meshy([
            "image-to-3d", "wait", task_id,
            "--timeout", "600",
            "--format", "json",
            "--no-update-check",
        ], timeout=660)
        if rc == 8:
            print(f"[WAIT TIMEOUT -> RESUME {attempt+1}] {name} ({task_id})", flush=True)
            continue
        if rc != 0 or not data:
            return {"status": "ERROR", "error": f"rc={rc} out={out[:300]} err={err[:300]}"}
        final_data = data
        break
    if not final_data:
        return {"status": "TIMEOUT", "error": "Timed out after 30 min"}

    res = final_data.get("result") or {}
    task_obj = res.get("task") if isinstance(res.get("task"), dict) else res
    status = task_obj.get("status") or ("SUCCEEDED" if final_data.get("ok") else "FAILED")
    credits = task_obj.get("consumed_credits", res.get("consumed_credits"))
    if status != "SUCCEEDED":
        return {"status": status, "consumed_credits": credits, "error": str(task_obj.get("task_error") or final_data.get("error"))}

    # Download GLB + thumbnail + meta.json
    d_rc, d_data, d_out, d_err = run_meshy([
        "image-to-3d", "get", task_id,
        "-o", str(out_dir),
        "--workspace", str(WORKSPACE),
        "--format", "json",
        "--no-update-check",
    ], timeout=300)
    if d_rc != 0:
        return {"status": "DOWNLOAD_ERROR", "consumed_credits": credits, "error": f"rc={d_rc} out={d_out[:300]} err={d_err[:300]}"}

    glbs = list(out_dir.glob("*.glb"))
    thumbs = list(out_dir.glob("*thumb*.png")) + list(out_dir.glob("*.png"))
    return {
        "status": "SUCCEEDED",
        "consumed_credits": credits,
        "glb": str(glbs[0]) if glbs else None,
        "thumbnail": str(thumbs[0]) if thumbs else None,
    }

def cmd_models():
    manifest = load_manifest()
    bal_before = check_balance()
    print(f"Balance BEFORE: {bal_before}", flush=True)

    # Canary submit first if alien_stalker not yet submitted
    first = ASSETS[0]
    if first[0] not in manifest["models"]:
        tid, err = submit_model(*first, manifest)
        if err:
            print(f"[FATAL CANARY] {err}", flush=True)
            sys.exit(2)
        print("[CANARY OK] First task accepted by Meshy Pro+ plan! Proceeding with remaining models...", flush=True)

    # Process in waves of 4 concurrent tasks so we stay gentle on Meshy queue limits
    BATCH_SIZE = 4
    for i in range(0, len(ASSETS), BATCH_SIZE):
        batch = ASSETS[i:i+BATCH_SIZE]
        pending = []
        for name, ref_file, pose_mode, tex_prompt in batch:
            rec = manifest["models"].get(name)
            if rec and rec.get("status") == "SUCCEEDED" and rec.get("glb") and Path(rec["glb"]).exists():
                print(f"[DONE CACHED] {name} -> {rec['glb']}", flush=True)
                continue
            tid, err = submit_model(name, ref_file, pose_mode, tex_prompt, manifest)
            if err:
                print(f"[SUBMIT ERROR] {name}: {err}", flush=True)
                if "EXIT_9" in err:
                    print("[STOPPING IMMEDIATELY due to exit 9 plan/credit error]", flush=True)
                    sys.exit(9)
                continue
            pending.append((name, tid))
            time.sleep(0.8)

        if not pending:
            continue
        print(f"[WAITING WAVE {i//BATCH_SIZE + 1}] {[n for n, _ in pending]} (typically 1-4 min)...", flush=True)
        with ThreadPoolExecutor(max_workers=len(pending)) as ex:
            futs = {ex.submit(wait_and_download_model, n, tid): n for n, tid in pending}
            for fut in as_completed(futs):
                n = futs[fut]
                info = fut.result()
                manifest["models"][n].update(info)
                save_manifest(manifest)
                print(f"[RESULT] {n}: status={info.get('status')} credits={info.get('consumed_credits')} glb={info.get('glb')}", flush=True)

    bal_after = check_balance()
    print(f"Balance AFTER models: {bal_after}", flush=True)
    ok = sum(1 for v in manifest["models"].values() if v.get("status") == "SUCCEEDED")
    print(f"SUMMARY MODELS: {ok}/{len(ASSETS)} SUCCEEDED", flush=True)

def wait_and_download_rig(name, rig_id):
    out_dir = RIGS_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    rc, data, out, err = run_meshy([
        "rigging", "wait", rig_id,
        "--timeout", "600",
        "--format", "json",
        "--no-update-check",
    ], timeout=660)
    if rc != 0 or not data:
        return {"status": "ERROR", "error": f"rc={rc} {err[:250]}"}
    res = data.get("result") or {}
    task_obj = res.get("task") if isinstance(res.get("task"), dict) else res
    status = task_obj.get("status") or ("SUCCEEDED" if data.get("ok") else "FAILED")
    credits = task_obj.get("consumed_credits", res.get("consumed_credits"))
    if status != "SUCCEEDED":
        return {"status": status, "consumed_credits": credits, "error": str(task_obj.get("task_error") or data.get("error"))}

    # Download rig GLB + list assets to fetch bundled walking & running GLBs (FREE!)
    run_meshy([
        "rigging", "get", rig_id,
        "-o", str(out_dir),
        "--workspace", str(WORKSPACE),
        "--format", "json",
        "--no-update-check",
    ], timeout=300)

    l_rc, l_data, _, _ = run_meshy([
        "download", "--resource", "rigging", "--task-id", rig_id,
        "--list", "--format", "json", "--no-update-check",
    ], timeout=120)
    saved = {"rig": None, "walk": None, "run": None}
    glbs = list(out_dir.glob("*.glb"))
    if glbs:
        saved["rig"] = str(glbs[0])

    avail_keys = []
    if l_rc == 0 and l_data and l_data.get("ok"):
        items = l_data.get("result", {}).get("assets") or []
        avail_keys = [a.get("key") for a in items if isinstance(a, dict) and a.get("key")]

    for label, key_cand in [
        ("walk", "result.basic_animations.walking_glb_url"),
        ("run",  "result.basic_animations.running_glb_url"),
    ]:
        if key_cand in avail_keys or not avail_keys:
            dst = out_dir / f"{name}_{label}.glb"
            if not dst.exists():
                d_rc, _, _, _ = run_meshy([
                    "download", "--resource", "rigging", "--task-id", rig_id,
                    "--asset", key_cand,
                    "--output", str(dst),
                    "--workspace", str(WORKSPACE),
                    "--format", "json",
                    "--no-update-check",
                ], timeout=240)
                if d_rc == 0 and dst.exists():
                    saved[label] = str(dst)
            else:
                saved[label] = str(dst)

    return {"status": "SUCCEEDED", "consumed_credits": credits, "files": saved, "avail_keys": avail_keys}

def wait_and_download_anim(name, anim_id):
    out_dir = ANIMS_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    rc, data, out, err = run_meshy([
        "animate", "wait", anim_id,
        "--timeout", "600",
        "--format", "json",
        "--no-update-check",
    ], timeout=660)
    if rc != 0 or not data:
        return {"status": "ERROR", "error": f"rc={rc} {err[:250]}"}
    res = data.get("result") or {}
    task_obj = res.get("task") if isinstance(res.get("task"), dict) else res
    status = task_obj.get("status") or ("SUCCEEDED" if data.get("ok") else "FAILED")
    credits = task_obj.get("consumed_credits", res.get("consumed_credits"))
    if status != "SUCCEEDED":
        return {"status": status, "consumed_credits": credits, "error": str(task_obj.get("task_error") or data.get("error"))}

    dst = out_dir / f"{name}_actions.glb"
    if not dst.exists():
        d_rc, _, d_out, d_err = run_meshy([
            "download", "--resource", "animate", "--task-id", anim_id,
            "--asset", "result.animation_glb_url",
            "--output", str(dst),
            "--workspace", str(WORKSPACE),
            "--format", "json",
            "--no-update-check",
        ], timeout=240)
        if d_rc != 0:
            # Fallback to animate get
            run_meshy([
                "animate", "get", anim_id,
                "-o", str(out_dir),
                "--workspace", str(WORKSPACE),
                "--format", "json",
                "--no-update-check",
            ], timeout=240)
    glbs = list(out_dir.glob("*.glb"))
    return {"status": "SUCCEEDED", "consumed_credits": credits, "glb": str(glbs[0]) if glbs else None}

def cmd_rig_and_animate():
    manifest = load_manifest()
    bal_before = check_balance()
    print(f"Balance BEFORE rig/anim: {bal_before}", flush=True)

    # 1. Inspect faces (<= 300k required by Meshy rigging) & submit rigging
    pending_rigs = []
    for name, cfg in RIG_TARGETS.items():
        mrec = manifest["models"].get(name)
        if not mrec or mrec.get("status") != "SUCCEEDED" or not mrec.get("glb"):
            print(f"[SKIP RIG] {name}: base model missing", flush=True)
            continue
        rrec = manifest["rigs"].get(name)
        if rrec and rrec.get("status") == "SUCCEEDED":
            print(f"[RIG CACHED] {name}", flush=True)
            continue
        if rrec and rrec.get("task_id") and rrec.get("status") == "SUBMITTED":
            pending_rigs.append((name, rrec["task_id"]))
            continue

        # Prefer Blender-decimated ~40k GLB if hero mesh exceeds Meshy's 300k rigging cap
        rig_glb = WORKSPACE / "rig_inputs" / f"{name}_40k.glb"
        use_local_upload = rig_glb.exists() and rig_glb.stat().st_size > 100_000
        check_path = str(rig_glb) if use_local_upload else mrec["glb"]

        # Face check
        f_rc, f_data, f_out, _ = run_meshy([
            "inspect", "faces", "--model", check_path,
            "--max-faces", "300000", "--format", "json", "--no-update-check",
        ], timeout=120)
        faces = f_data.get("result", {}).get("face_count") if f_data else None
        print(f"[FACE CHECK] {name} ({'40k' if use_local_upload else 'hero'}): rc={f_rc} faces={faces}", flush=True)
        if f_rc != 0:
            manifest["rigs"][name] = {"status": "SKIPPED_FACES", "faces": faces}
            save_manifest(manifest)
            continue

        create_args = ["rigging", "create"]
        if use_local_upload:
            create_args += ["--model-url", str(rig_glb)]
        else:
            create_args += ["--input-task-id", mrec["task_id"]]
        create_args += [
            "--height-meters", str(cfg["height"]),
            "--async", "--format", "json", "--no-update-check",
        ]
        rc, data, out, err = run_meshy(create_args, timeout=180)
        if rc == 9:
            print(f"[STOP EXIT 9] {out or err}", flush=True)
            sys.exit(9)
        if rc != 0 or not data or not data.get("ok"):
            print(f"[RIG SUBMIT FAIL] {name}: {out[:250]} {err[:250]}", flush=True)
            manifest["rigs"][name] = {"status": "SUBMIT_FAILED", "error": (out or err)[:300]}
            save_manifest(manifest)
            continue
        rig_id = data["result"]["submission"]["task_id"]
        manifest["rigs"][name] = {
            "resource": "rigging",
            "task_id": rig_id,
            "parent_task_id": mrec["task_id"],
            "faces": faces,
            "status": "SUBMITTED",
        }
        save_manifest(manifest)
        pending_rigs.append((name, rig_id))
        print(f"[RIG ACCEPTED] {name} -> {rig_id}", flush=True)
        time.sleep(0.5)

    if pending_rigs:
        print(f"[WAITING RIGS] {[n for n, _ in pending_rigs]}...", flush=True)
        with ThreadPoolExecutor(max_workers=min(6, len(pending_rigs))) as ex:
            futs = {ex.submit(wait_and_download_rig, n, rid): n for n, rid in pending_rigs}
            for fut in as_completed(futs):
                n = futs[fut]
                info = fut.result()
                manifest["rigs"][n].update(info)
                save_manifest(manifest)
                print(f"[RIG RESULT] {n}: {info.get('status')} credits={info.get('consumed_credits')} files={info.get('files')}", flush=True)

    # 2. Submit combined attack+death animations (1 task per rigged character)
    pending_anims = []
    for name, cfg in RIG_TARGETS.items():
        rrec = manifest["rigs"].get(name)
        if not rrec or rrec.get("status") != "SUCCEEDED":
            continue
        arec = manifest["anims"].get(name)
        if arec and arec.get("status") == "SUCCEEDED":
            print(f"[ANIM CACHED] {name}", flush=True)
            continue
        if arec and arec.get("task_id") and arec.get("status") == "SUBMITTED":
            pending_anims.append((name, arec["task_id"]))
            continue

        rc, data, out, err = run_meshy([
            "animate", "create",
            "--rig-task-id", rrec["task_id"],
            "--action-ids", cfg["actions"],
            "--async", "--format", "json", "--no-update-check",
        ], timeout=120)
        if rc == 9:
            print(f"[STOP EXIT 9] {out or err}", flush=True)
            sys.exit(9)
        if rc != 0 or not data or not data.get("ok"):
            print(f"[ANIM SUBMIT FAIL] {name}: {out[:250]} {err[:250]}", flush=True)
            manifest["anims"][name] = {"status": "SUBMIT_FAILED", "error": (out or err)[:300]}
            save_manifest(manifest)
            continue
        anim_id = data["result"]["submission"]["task_id"]
        manifest["anims"][name] = {
            "resource": "animate",
            "task_id": anim_id,
            "parent_task_id": rrec["task_id"],
            "action_ids": cfg["actions"],
            "status": "SUBMITTED",
        }
        save_manifest(manifest)
        pending_anims.append((name, anim_id))
        print(f"[ANIM ACCEPTED] {name} (actions={cfg['actions']}) -> {anim_id}", flush=True)
        time.sleep(0.5)

    if pending_anims:
        print(f"[WAITING ANIMS] {[n for n, _ in pending_anims]}...", flush=True)
        with ThreadPoolExecutor(max_workers=min(6, len(pending_anims))) as ex:
            futs = {ex.submit(wait_and_download_anim, n, aid): n for n, aid in pending_anims}
            for fut in as_completed(futs):
                n = futs[fut]
                info = fut.result()
                manifest["anims"][n].update(info)
                save_manifest(manifest)
                print(f"[ANIM RESULT] {n}: {info.get('status')} credits={info.get('consumed_credits')} glb={info.get('glb')}", flush=True)

    bal_after = check_balance()
    print(f"Balance AFTER rig/anim: {bal_after}", flush=True)

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("models", "all"):
        cmd_models()
    if mode in ("rig", "all"):
        cmd_rig_and_animate()
