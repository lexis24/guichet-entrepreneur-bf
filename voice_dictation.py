"""Composant autonome de dictée vocale pour Shiny for Python.

Le navigateur capture un enregistrement avec ``MediaRecorder`` puis l'envoie
au serveur sous forme de Base64. Le serveur le transmet à Groq Whisper et
réinjecte le texte dans le champ de saisie du chat.
"""

from __future__ import annotations

import base64
import binascii
import asyncio
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from groq import Groq
from shiny import reactive, ui

load_dotenv()

logger = logging.getLogger(__name__)
MAX_AUDIO_BYTES = 25 * 1024 * 1024
_groq_client: Groq | None = None


def _get_groq_client() -> Groq:
    global _groq_client
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("La variable d'environnement GROQ_API_KEY est manquante.")
    if _groq_client is None:
        _groq_client = Groq(api_key=api_key)
    return _groq_client


def transcribe_audio(
    audio_bytes_or_path: bytes | str | os.PathLike[str],
    file_extension: str = ".webm",
) -> str:
    """Transcrit des octets audio ou un chemin de fichier via Groq Whisper."""
    temporary_path: str | None = None
    if isinstance(audio_bytes_or_path, (str, os.PathLike)):
        audio_path = Path(audio_bytes_or_path)
    else:
        if not audio_bytes_or_path:
            raise ValueError("L'enregistrement audio est vide.")
        if len(audio_bytes_or_path) > MAX_AUDIO_BYTES:
            raise ValueError("Enregistrement trop volumineux (maximum 25 Mo).")
        suffix = file_extension if file_extension.startswith(".") else f".{file_extension}"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
            temporary.write(audio_bytes_or_path)
            temporary_path = temporary.name
        audio_path = Path(temporary_path)

    try:
        with audio_path.open("rb") as audio_file:
            transcription = _get_groq_client().audio.transcriptions.create(
                file=audio_file,
                model="whisper-large-v3",
                language="fr",
                response_format="verbose_json",
            )
        text = transcription.text.strip()
        if not text:
            raise ValueError("Aucune parole détectée. Veuillez réessayer.")
        return text
    finally:
        if temporary_path:
            try:
                audio_path.unlink()
            except FileNotFoundError:
                pass


def voice_dictation_ui(target_input_id: str = "chat_user_input") -> ui.Tag:
    """Retourne le bouton micro, son style et son contrôleur JavaScript."""
    button_id = f"voice-dictation-{target_input_id.replace('_', '-')}"
    input_id = target_input_id.replace("\\", "\\\\").replace('"', '\\"')

    css = """
    .vd-mic-wrapper {
        position: absolute; right: 56px; bottom: 4px; z-index: 2;
        display: inline-flex; align-items: center; gap: 4px;
    }
    .shiny-chat-footer { display: contents; }
    .shiny-chat-input { position: relative; }
    .shiny-chat-input .vd-mic-btn {
        width: 32px; height: 32px; padding: 0; border-radius: 50%;
        display: inline-flex; align-items: center; justify-content: center;
        border: 1px solid transparent; background: transparent; color: #667085;
        cursor: pointer; transition: all .2s ease-in-out;
    }
    .shiny-chat-input .vd-mic-btn:hover {
        background: #eef2f6; border-color: #d0d5dd;
    }
    .shiny-chat-input .vd-mic-btn.recording {
        color: #fff; background: #dc3545; border-color: #dc3545;
        animation: vd-pulse 1.2s infinite;
    }
    @keyframes vd-pulse {
        0% { box-shadow: 0 0 0 0 rgba(220,53,69,.7); }
        70% { box-shadow: 0 0 0 10px rgba(220,53,69,0); }
        100% { box-shadow: 0 0 0 0 rgba(220,53,69,0); }
    }
    .vd-mic-status {
        color: #667085; font-size: .8rem; white-space: nowrap;
    }
    .vd-mic-btn.recording + .vd-mic-status { color: #dc3545; }
    """

    javascript = f"""
    (() => {{
        let recorder = null;
        let stream = null;
        let chunks = [];
        let baseText = "";
        let starting = false;
        let recording = false;
        let safetyTimer = null;

        const getComposer = () => document.querySelector(
            "#{input_id} [role='textbox'], #{input_id}"
        );
        const getComposerText = () => {{
            const composer = getComposer();
            return composer?.value || composer?.innerText || composer?.textContent || "";
        }};
        const setState = (state) => {{
            const button = document.getElementById("{button_id}");
            const status = document.getElementById("{button_id}-status");
            if (!button || !status) return;
            const isRecording = state === "recording";
            const isProcessing = state === "processing";
            button.classList.toggle("recording", isRecording);
            button.classList.toggle("processing", isProcessing);
            button.disabled = isProcessing;
            button.setAttribute("aria-label",
                isRecording ? "Arrêter la dictée vocale" :
                isProcessing ? "Transcription en cours" :
                "Commencer la dictée vocale");
            button.title = isRecording ? "Arrêter l'enregistrement" :
                isProcessing ? "Transcription en cours" : "Commencer la dictée vocale";
            status.textContent = isRecording ? "Enregistrement…" :
                isProcessing ? "Transcription…" : "";
        }};
        const sendError = (message, detail) => {{
            console.error("Dictée vocale :", detail || message);
            Shiny.setInputValue("voice_audio_error", message, {{priority: "event"}});
        }};
        const chooseMimeType = () => [
            "audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"
        ].find(type => MediaRecorder.isTypeSupported(type)) || "";

        const bindButton = () => {{
            const button = document.getElementById("{button_id}");
            const status = document.getElementById("{button_id}-status");
            if (!button || !status || button.dataset.vdBound === "true") return;
            button.dataset.vdBound = "true";
            button.addEventListener("click", async () => {{
                if (starting) return;
                if (recording && recorder && recorder.state !== "inactive") {{
                    recording = false;
                    clearTimeout(safetyTimer);
                    setState("processing");
                    recorder.stop();
                    return;
                }}
                starting = true;
                try {{
                    baseText = getComposerText().trim();
                    if (!navigator.mediaDevices?.getUserMedia ||
                        typeof MediaRecorder === "undefined") {{
                        throw new Error("microphone_incompatible");
                    }}
                    const mimeType = chooseMimeType();
                    if (!mimeType) throw new Error("format_incompatible");
                    stream = await navigator.mediaDevices.getUserMedia({{audio: true}});
                    recorder = new MediaRecorder(stream, {{mimeType}});
                    chunks = [];
                    recorder.ondataavailable = event => {{
                        if (event.data.size) chunks.push(event.data);
                    }};
                    recorder.onstop = () => {{
                        const blob = new Blob(
                            chunks, {{type: recorder.mimeType || mimeType}}
                        );
                        if (!blob.size) {{
                            setState("idle");
                            sendError("Aucun audio n’a été enregistré.");
                            return;
                        }}
                        const reader = new FileReader();
                        reader.onloadend = () => {{
                            const result = String(reader.result || "");
                            const comma = result.indexOf(",");
                            if (comma < 0) {{
                                setState("idle");
                                sendError("Impossible de lire l’enregistrement audio.");
                                return;
                            }}
                            Shiny.setInputValue("voice_audio_data", {{
                                base64: result.slice(comma + 1),
                                target: "{input_id}",
                                base_text: baseText,
                                mime_type: blob.type,
                                timestamp: Date.now()
                            }}, {{priority: "event"}});
                        }};
                        reader.onerror = () => {{
                            setState("idle");
                            sendError("Impossible de lire l’enregistrement audio.");
                        }};
                        reader.readAsDataURL(blob);
                        if (stream) stream.getTracks().forEach(track => track.stop());
                        stream = null;
                    }};
                    recorder.start();
                    recording = true;
                    starting = false;
                    setState("recording");
                    safetyTimer = setTimeout(() => {{
                        if (recording) {{
                            sendError("L’enregistrement a été arrêté après 60 secondes.");
                            button.click();
                        }}
                    }}, 60000);
                }} catch (error) {{
                    starting = false;
                    recording = false;
                    if (stream) stream.getTracks().forEach(track => track.stop());
                    stream = null;
                    setState("idle");
                    const message = error.message === "format_incompatible"
                        ? "Votre navigateur ne prend pas en charge un format audio compatible."
                        : error.message === "microphone_incompatible"
                        ? "Votre navigateur ne prend pas en charge la dictée vocale."
                        : "Impossible d’accéder au microphone. Vérifiez son autorisation.";
                    sendError(message, error);
                }}
            }});
        }};

        const moveMicrophone = () => {{
            const microphone = document.getElementById("{button_id}");
            const sendButton = document.querySelector(
                "#chat .shiny-chat-btn-send"
            );
            const inputBar = sendButton?.closest(".shiny-chat-input");
            if (!microphone || !inputBar || !sendButton) return false;
            const wrapper = microphone.closest(".vd-mic-wrapper");
            if (wrapper && wrapper.parentElement !== inputBar) {{
                inputBar.appendChild(wrapper);
            }}
            bindButton();
            return true;
        }};

        const observer = new MutationObserver(() => {{
            moveMicrophone();
            bindButton();
        }});
        observer.observe(document.body, {{childList: true, subtree: true}});
        Shiny.addCustomMessageHandler("voice_dictation_state", message => {{
            if (message?.target === "{input_id}") setState(message.state || "idle");
        }});
        moveMicrophone();
        bindButton();
    }})();
    """

    mic_svg = ui.HTML(
        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" '
        'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>'
        '<path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/>'
        '<line x1="8" y1="23" x2="16" y2="23"/></svg>'
    )
    return ui.div(
        ui.tags.style(css),
        ui.tags.button(
            mic_svg, id=button_id, class_="vd-mic-btn", type="button",
            title="Commencer la dictée vocale", aria_label="Commencer la dictée vocale",
        ),
        ui.tags.span(id=f"{button_id}-status", class_="vd-mic-status", aria_live="polite"),
        ui.tags.script(javascript),
        class_="vd-mic-wrapper",
    )


def init_voice_dictation(
    input: Any,
    output: Any,
    session: Any,
    target_input_id: str = "chat_user_input",
    chat: Any | None = None,
) -> None:
    """Installe le handler serveur et insère chaque transcription dans l'input."""

    @reactive.Effect
    @reactive.event(input.voice_audio_data)
    async def _handle_transcription() -> None:
        payload = input.voice_audio_data()
        if not isinstance(payload, dict) or payload.get("target") != target_input_id:
            return
        try:
            encoded_audio = payload["base64"]
            if not isinstance(encoded_audio, str):
                raise ValueError("Données audio invalides.")
            audio_bytes = base64.b64decode(encoded_audio, validate=True)
            if len(audio_bytes) > MAX_AUDIO_BYTES:
                raise ValueError("Enregistrement trop volumineux (maximum 25 Mo).")
            current_value = str(payload.get("base_text") or "")
            mime = str(
                payload.get("mime_type") or payload.get("mime") or "audio/webm"
            ).lower()
            extension = {
                "audio/webm": ".webm",
                "audio/ogg": ".ogg",
                "audio/mp4": ".mp4",
                "audio/wav": ".wav",
                "audio/wave": ".wav",
                "audio/x-wav": ".wav",
            }.get(mime.split(";")[0], ".webm")
            text = await asyncio.to_thread(
                transcribe_audio, audio_bytes, extension
            )

            if chat is not None:
                chat.update_user_input(
                    value=f"{current_value}{' ' if current_value else ''}{text}",
                    focus=True,
                )
            else:
                ui.update_text(
                    target_input_id,
                    value=f"{current_value}{' ' if current_value else ''}{text}",
                )
            await session.send_custom_message(
                "voice_dictation_state",
                {"target": target_input_id, "state": "idle"},
            )
        except (KeyError, TypeError, ValueError, binascii.Error) as error:
            logger.warning("Données de dictée invalides: %s", error)
            ui.notification_show(f"Erreur de dictée : {error}", type="error", duration=4)
            await session.send_custom_message(
                "voice_dictation_state",
                {"target": target_input_id, "state": "idle"},
            )
        except RuntimeError as error:
            logger.error("Configuration de la dictée invalide: %s", error)
            ui.notification_show(
                "La dictée vocale n’est pas configurée. Vérifiez GROQ_API_KEY.",
                type="error",
                duration=6,
            )
            await session.send_custom_message(
                "voice_dictation_state",
                {"target": target_input_id, "state": "idle"},
            )
        except Exception as error:
            logger.exception("Échec de la transcription vocale")
            ui.notification_show(
                "Impossible de transcrire l’enregistrement. Veuillez réessayer.",
                type="error",
                duration=6,
            )
            await session.send_custom_message(
                "voice_dictation_state",
                {"target": target_input_id, "state": "idle"},
            )

    @reactive.Effect
    @reactive.event(input.voice_audio_error)
    def _show_voice_error() -> None:
        error = input.voice_audio_error()
        if error:
            ui.notification_show(str(error), type="error", duration=5)
