import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, jsonify, render_template, request

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(ROOT / ".hf-cache"))
MODEL_ID = "CohereLabs/cohere-transcribe-2.0-nano"
PORT = int(os.environ.get("TRANSCRIPTION_PORT", "7860"))
LANGUAGES = {"ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"}
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
lock = threading.Lock()
jobs_lock = threading.Lock()
jobs: dict[str, dict[str, object]] = {}
model = None
processor = None
dictation_process = None
dictation_profile = None
dictation_lock = threading.Lock()


@app.before_request
def local_requests_only():
    # A browser on another site must not be able to submit local jobs.
    allowed_hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
    if request.host not in allowed_hosts:
        return jsonify(error="Origen no permitido."), 403
    origin = request.headers.get("Origin")
    if origin and urlparse(origin).netloc not in allowed_hosts:
        return jsonify(error="Origen no permitido."), 403


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/version-aplicacion")
def app_version():
    return jsonify(chunk_progress=True, advanced_options=True, global_dictation=True)


@app.get("/dictado/estado")
def dictation_status():
    with dictation_lock:
        active = dictation_process is not None and dictation_process.poll() is None
        profile = dictation_profile if active else None
    return jsonify(active=active, profile=profile)


@app.get("/estado-procesamiento")
def processing_status():
    return jsonify(busy=lock.locked())


@app.post("/dictado/activar")
def enable_dictation():
    global dictation_process, dictation_profile
    if os.name != "nt":
        return jsonify(error="El dictado global está disponible solo en Windows."), 400
    if not request.is_json:
        return jsonify(error="Solicitud no válida."), 400
    profile = request.get_json(silent=True)
    if not isinstance(profile, dict):
        return jsonify(error="Configuración de dictado no válida."), 400
    language = profile.get("language", "")
    mode = profile.get("mode", "verbatim")
    action = profile.get("action", "paste")
    try:
        modifiers = int(profile.get("modifiers", 2))
        key = int(profile.get("key", 75))
    except (ValueError, TypeError, OverflowError):
        return jsonify(error="Atajo de teclado no válido."), 400
    if not isinstance(language, str) or not isinstance(mode, str) or language not in LANGUAGES | {""} or mode not in {"verbatim", "clean"}:
        return jsonify(error="Idioma o estilo no válido."), 400
    if modifiers not in {1, 2, 3, 5, 6} or key not in set(range(65, 91)) | set(range(48, 58)) | set(range(112, 124)) | {32} or not isinstance(action, str) or action not in {"clipboard", "paste"}:
        return jsonify(error="Configuración de dictado no válida."), 400
    with dictation_lock:
        if dictation_process is not None and dictation_process.poll() is None:
            return jsonify(active=True, profile=dictation_profile)
        process = None
        try:
            process = subprocess.Popen(
                [sys.executable, str(ROOT / "dictado_windows.py"), str(PORT), str(os.getpid()), language, mode, str(modifiers), str(key), action],
                cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW,
            )
            result_queue: queue.Queue[str] = queue.Queue(maxsize=1)
            stdout = process.stdout
            if stdout is None:
                raise RuntimeError("No se pudo recibir el estado del dictado.")
            reader = threading.Thread(target=lambda: result_queue.put(stdout.readline()), daemon=True)
            reader.start()
            try:
                line = result_queue.get(timeout=12)
                result = json.loads(line)
            except (queue.Empty, ValueError):
                process.terminate()
                process.wait(timeout=5)
                reader.join(timeout=1)
                stdout.close()
                return jsonify(error="No se pudo iniciar el dictado global. Revisa los permisos de Windows."), 500
            reader.join(timeout=1)
            stdout.close()
            if not result.get("ready"):
                process.wait(timeout=5)
                return jsonify(error=result.get("error", "No se pudo activar el atajo.")), 409
            dictation_process = process
            dictation_profile = {"language": language, "mode": mode, "modifiers": modifiers, "key": key, "action": action}
            return jsonify(active=True, profile=dictation_profile)
        except Exception:
            app.logger.exception("Error al activar el dictado global")
            if process is not None and process.poll() is None:
                try:
                    process.terminate()
                    process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    app.logger.warning("No se pudo detener el proceso de dictado", exc_info=True)
            return jsonify(error="No se pudo iniciar el dictado global."), 500


@app.post("/dictado/desactivar")
def disable_dictation():
    global dictation_process, dictation_profile
    if not request.is_json:
        return jsonify(error="Solicitud no válida."), 400
    with dictation_lock:
        if dictation_process is not None and dictation_process.poll() is None:
            try:
                dictation_process.terminate()
                dictation_process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                app.logger.exception("No se pudo desactivar el dictado global")
                return jsonify(error="No se pudo desactivar el atajo. Inténtalo nuevamente."), 500
        dictation_process = None
        dictation_profile = None
    return jsonify(active=False)


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify(error="El archivo supera el límite de 500 MB."), 413


@app.post("/transcribir")
def transcribe():
    audio = request.files.get("audio")
    language = request.form.get("language", "")
    mode = request.form.get("mode", "verbatim")
    try:
        options = {
            "device": request.form.get("device", "auto"),
            "beams": int(request.form.get("beams", "1")),
            "chunk_seconds": int(request.form.get("chunk_seconds", "35")),
            "temperature": float(request.form.get("temperature", "0")),
            "max_tokens": int(request.form.get("max_tokens", "0")),
            "timestamps": request.form.get("timestamps", "false") == "true",
        }
    except ValueError:
        return jsonify(error="Revisa los valores de las opciones adicionales."), 400
    if not audio or not audio.filename:
        return jsonify(error="Selecciona un archivo de audio o video."), 400
    if language and language not in LANGUAGES or mode not in {"verbatim", "clean"}:
        return jsonify(error="Opciones de transcripción no válidas."), 400
    if (options["device"] not in {"auto", "cpu", "cuda"} or not 1 <= options["beams"] <= 6
        or not 10 <= options["chunk_seconds"] <= 35 or not 0 <= options["temperature"] <= 1
        or not (options["max_tokens"] == 0 or 16 <= options["max_tokens"] <= 480)):
        return jsonify(error="Una o más opciones adicionales están fuera del rango permitido."), 400
    if options["timestamps"] and options["beams"] != 1:
        return jsonify(error="Las marcas de tiempo requieren una sola alternativa de búsqueda."), 400
    if not lock.acquire(blocking=False):
        return jsonify(error="Ya hay una transcripción en curso. Espera a que termine."), 409
    temp = None
    job_id = None
    try:
        temp = tempfile.TemporaryDirectory(prefix="cohere-audio-", dir=ROOT)
        source = Path(temp.name) / "input"
        audio.save(source)
        job_id = uuid.uuid4().hex
        with jobs_lock:
            # Only one job can run at a time. Keep a few completed results for reloads.
            while len(jobs) >= 10:
                jobs.pop(next(iter(jobs)))
            jobs[job_id] = {"state": "preparing", "stage": 1}
        worker = threading.Thread(target=run_transcription, args=(job_id, temp, source, language, mode, options), daemon=True)
        worker.start()
        return jsonify(job_id=job_id), 202
    except Exception:
        app.logger.exception("Error al iniciar la transcripción")
        try:
            if temp is not None:
                temp.cleanup()
        except Exception:
            app.logger.warning("No se pudo eliminar el archivo temporal", exc_info=True)
        finally:
            if job_id is not None:
                with jobs_lock:
                    jobs.pop(job_id, None)
            lock.release()
        return jsonify(error="No se pudo iniciar la transcripción."), 500


@app.get("/transcripciones/<job_id>")
def transcription_status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            return jsonify(error="No se encontró la transcripción. Es posible que se haya reiniciado la aplicación."), 404
        return jsonify(job.copy())


def update_job(job_id, **values):
    with jobs_lock:
        jobs[job_id].update(values)


def generate_in_chunks(inputs, speech_model, torch_module, on_progress, options, audio_processor, offsets, language):
    """Generate each processor-defined chunk separately, retaining its original order."""
    chunk_index = inputs["audio_chunk_index"]
    total_chunks = len(chunk_index)
    # The feature mask tracks real audio frames, excluding padding. Weighting by
    # duration makes a short last chunk count less than a full-length chunk.
    weights = inputs["attention_mask"].sum(dim=1).tolist()
    total_frames = sum(weights)
    completed_frames = 0
    sequences = []
    timed_words = []
    alignment_warnings = []
    generation_options = {"num_beams": options["beams"]}
    if options["temperature"] > 0:
        generation_options.update(do_sample=True, temperature=options["temperature"])
    if options["max_tokens"]:
        generation_options["max_new_tokens"] = options["max_tokens"]
    if options["timestamps"]:
        generation_options["return_alignment_logits"] = True
    on_progress(0, 0, total_chunks)
    with torch_module.inference_mode():
        for index, weight in enumerate(weights):
            chunk_inputs = {}
            for key, value in inputs.items():
                if key == "audio_chunk_index":
                    chunk_inputs[key] = [value[index]]
                else:
                    chunk = value[index : index + 1]
                    if chunk.is_floating_point():
                        chunk = chunk.to(device=speech_model.device, dtype=speech_model.dtype)
                    else:
                        chunk = chunk.to(device=speech_model.device)
                    chunk_inputs[key] = chunk
            output = speech_model.generate(**chunk_inputs, **generation_options)
            sequence = output.sequences if options["timestamps"] else output
            sequences.append(sequence[0].cpu())
            if options["timestamps"]:
                chunk_text = audio_processor.decode(sequence, skip_special_tokens=True)[0]
                if chunk_text.strip():
                    alignment = audio_processor.align_word_timestamps(
                        chunk_text, output.alignment_logits, chunk_inputs["attention_mask"], language=language or None
                    )
                    for word in alignment["chunks"]:
                        start, end = word["timestamp"]
                        timed_words.append({"text": word["text"], "start": round(offsets[index] + start, 2), "end": round(offsets[index] + end, 2)})
                    if alignment.get("unaligned_words") or alignment.get("alignment_error"):
                        alignment_warnings.append(f"Fragmento {index + 1}: algunas palabras no se pudieron alinear con precisión.")
            completed_frames += weight
            percentage = 100 * completed_frames / total_frames if total_frames else 100 * (index + 1) / total_chunks
            on_progress(percentage, index + 1, total_chunks)
    return sequences, timed_words, alignment_warnings


def run_transcription(job_id, temp, source, language, mode, options):
    global model, processor
    started = time.monotonic()
    outcome: dict[str, object] = {"state": "error", "error": "No se pudo completar la transcripción."}
    try:
        import numpy as np
        import torch
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

        # Decode locally to 16 kHz mono; avoids requiring TorchCodec DLLs on Windows.
        output = Path(temp.name) / "audio.f32"
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", str(output)],
            check=False, capture_output=True, timeout=1800,
        )
        if result.returncode:
            raise ValueError("FFmpeg no pudo leer el archivo. Comprueba que contenga audio válido.")
        samples = np.fromfile(output, dtype="<f4")
        if not samples.size:
            raise ValueError("El archivo no contiene audio.")
        update_job(job_id, state="loading", stage=2)
        if options["device"] == "cuda" and not torch.cuda.is_available():
            raise ValueError("No hay una GPU NVIDIA compatible con CUDA disponible en esta instalación.")
        device = "cuda" if options["device"] == "cuda" or (options["device"] == "auto" and torch.cuda.is_available()) else "cpu"
        if processor is None or model is None:
            loaded_processor = AutoProcessor.from_pretrained(MODEL_ID)
            loaded_model = AutoModelForSpeechSeq2Seq.from_pretrained(MODEL_ID)
            loaded_model.to(device)
            loaded_model.eval()
            processor, model = loaded_processor, loaded_model
        elif model.device.type != device:
            model.to(device)
        update_job(job_id, state="processing", stage=3, progress=0, chunks_done=0, chunks_total=None)
        processor.feature_extractor.max_audio_clip_s = options["chunk_seconds"]
        offsets = []
        if options["timestamps"]:
            split_audio = processor.feature_extractor._split_audio_chunks_energy(torch.from_numpy(samples))
            offset = 0
            for chunk in split_audio:
                offsets.append(offset / 16000)
                offset += len(chunk)
        inputs = processor.apply_transcription_request(samples, language=language or None, transcript_mode=mode)
        def report_progress(percent, completed, total):
            update_job(job_id, progress=round(percent, 1), chunks_done=completed, chunks_total=total)

        if options["timestamps"] and len(offsets) != len(inputs["audio_chunk_index"]):
            raise ValueError("No se pudieron calcular las marcas de tiempo para los fragmentos.")
        sequences, timed_words, alignment_warnings = generate_in_chunks(inputs, model, torch, report_progress, options, processor, offsets, language)
        update_job(job_id, state="finishing", stage=4)
        outputs = torch.nn.utils.rnn.pad_sequence(
            sequences, batch_first=True, padding_value=processor.tokenizer.pad_token_id
        )
        text = processor.decode(outputs, skip_special_tokens=True, audio_chunk_index=inputs["audio_chunk_index"])[0]
        outcome = {"state": "done", "stage": 4, "text": text, "timestamps": timed_words,
                   "alignment_warnings": alignment_warnings,
                   "device": "GPU NVIDIA (CUDA)" if model.device.type == "cuda" else "CPU",
                   "seconds": round(time.monotonic() - started, 1), "audio_seconds": round(len(samples) / 16000, 1)}
    except Exception as exc:
        app.logger.exception("Error al transcribir")
        outcome = {"state": "error", "error": f"No se pudo transcribir: {exc}"}
    finally:
        try:
            temp.cleanup()
        except Exception:
            app.logger.warning("No se pudo eliminar el archivo temporal", exc_info=True)
        finally:
            # A poller must never see a terminal state while a new job is still blocked.
            with jobs_lock:
                lock.release()
                jobs[job_id].update(outcome)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT, threaded=True, debug=False)
