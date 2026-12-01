"""
web.api.models — Pydantic schemas for request/response validation.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    TRANSCRIBING = "transcribing"
    ANALYZING = "analyzing"
    AWAITING_REVIEW = "awaiting_review"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobMode(str, enum.Enum):
    CLIPPER = "clipper"
    HIGHLIGHT_REEL = "highlight_reel"
    STORY_RECAP = "story_recap"


class TrackingMode(str, enum.Enum):
    FACE = "face"
    ACTION = "action"
    AUTO = "auto"


class HookTemplate(str, enum.Enum):
    NONE = "none"
    QUOTE = "quote"
    TYPEWRITER = "typewriter"
    BREAKING_NEWS = "breaking_news"
    SCOREBOARD = "scoreboard"


class HookAudioSfx(str, enum.Enum):
    NONE = "none"
    AUTO = "auto"
    WHOOSH = "whoosh"
    TYPEWRITER = "typewriter"
    NEWS_CHIME = "news_chime"
    WHISTLE = "whistle"


class SourcePlatform(str, enum.Enum):
    YOUTUBE = "youtube"
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"
    GDRIVE = "gdrive"


class AspectRatio(str, enum.Enum):
    RATIO_9_16 = "9:16"
    RATIO_16_9 = "16:9"
    RATIO_1_1 = "1:1"
    RATIO_3_4 = "3:4"
    RATIO_4_5 = "4:5"


class FontStyle(str, enum.Enum):
    DEFAULT = "DEFAULT"
    STORYTELLER = "STORYTELLER"
    HORMOZI = "HORMOZI"
    CINEMATIC = "CINEMATIC"


class FaceDetector(str, enum.Enum):
    MEDIAPIPE = "mediapipe"
    YOLO = "yolo"


class AIProvider(str, enum.Enum):
    GEMINI = "gemini"
    NVIDIA = "nvidia"
    VLLM = "vllm"


class WhisperDevice(str, enum.Enum):
    CUDA = "cuda"
    CPU = "cpu"
    AUTO = "auto"


# ---------------------------------------------------------------------------
# Job Creation Request
# ---------------------------------------------------------------------------

class JobCreateRequest(BaseModel):
    """Payload to create a new clipping job."""

    # Source
    url: Optional[str] = Field(None, description="Video URL to process")
    upload_filename: Optional[str] = Field(None, description="Filename of an uploaded video")
    source: SourcePlatform = Field(SourcePlatform.YOUTUBE, description="Source platform")
    reuse_job_id: Optional[str] = Field(
        None, pattern=r"^[a-zA-Z0-9_-]{1,64}$",
        description="Existing Job ID to reuse its downloads and JSON",
    )

    # Main settings
    clips: int = Field(7, ge=1, le=30, description="Number of clips to generate")
    ratio: AspectRatio = Field(AspectRatio.RATIO_9_16, description="Output aspect ratio")
    source_height: str = Field("max", description="Source download max height")
    render_height: str = Field("1080", description="Target output height")

    # Content & Hook
    words_per_sub: int = Field(5, ge=1, le=15)
    hook_duration: int = Field(3, ge=1, le=10)
    use_broll: bool = True
    use_hook_glitch: bool = True
    use_auto_bgm: bool = True
    use_karaoke_effect: bool = True
    use_split_screen: bool = False
    use_camera_switch: bool = False
    no_subs: bool = False

    # Hook V2
    hook_v2: bool = False
    hook_v2_items: int = Field(3, ge=2, le=6)
    no_segment_trim: bool = False
    silence_trim: bool = False

    # Subtitle & Typography
    font_style: FontStyle = FontStyle.HORMOZI
    advanced_text: bool = False
    static_crop: bool = False

    # Whisper
    whisper_model: str = "small"
    whisper_device: WhisperDevice = WhisperDevice.AUTO
    whisper_compute_type: str = "auto"
    use_dlp_subs: bool = False

    # AI
    ai_provider: AIProvider = AIProvider.GEMINI
    gemini_model: str = "gemini-4-hydrogen"
    gemini_auto_fallback: bool = True
    gemini_fallback_models: list[str] = Field(
        default_factory=lambda: ["gemini-3.8-flash", "gemini-3.6-flash"],
        description="Ordered Gemini fallback models when primary is busy/unavailable",
    )
    vllm_model: Optional[str] = Field(
        None, min_length=1, max_length=256, pattern=r"^[A-Za-z0-9._:/@+-]+$",
        description="Served vLLM model or alias; omitted uses the operator default",
    )
    local_max_tokens: Optional[int] = Field(
        None, strict=True, ge=1, le=131072,
        description="Maximum vLLM output tokens; omitted uses the operator default",
    )
    face_detector: FaceDetector = FaceDetector.MEDIAPIPE
    load_gemini_json: bool = False

    # Voice-Over Commentary (edge-tts, free)
    voiceover: bool = False
    voiceover_lang: str = Field("id", pattern=r"^(id|en)$")
    voiceover_style: str = Field("analysis", pattern=r"^(analysis|reaction|lesson|summary)$")
    voiceover_length: str = Field("short", pattern=r"^(short|normal|long)$")
    voiceover_voice: Optional[str] = None
    voiceover_volume: float = Field(1.0, ge=0.0, le=2.0)
    original_volume: float = Field(0.15, ge=0.0, le=1.0)
    edge_glow: bool = False
    edge_glow_mode: str = Field("smooth", pattern=r"^(default|smooth|full)$")

    # Watermark
    watermark_enabled: bool = False
    watermark_text: Optional[str] = Field(None, max_length=80)
    watermark_position: str = Field(
        "top-right",
        pattern=r"^(top-left|top-center|top-right|center-left|center|center-right|bottom-left|bottom-center|bottom-right)$",
    )
    watermark_opacity: int = Field(70, ge=1, le=100)

    # Creative Modes, Review Before Render, Hook Templates & Motion Tracking
    job_mode: JobMode = JobMode.CLIPPER
    tracking_mode: TrackingMode = TrackingMode.FACE
    compile_reel: bool = False
    review_before_render: bool = False
    hook_template: HookTemplate = HookTemplate.NONE
    hook_template_text: str = Field("", max_length=160)
    hook_template_subtitle: str = Field("", max_length=160)
    hook_audio_sfx: HookAudioSfx = HookAudioSfx.NONE
    scoreboard_team_a: str = Field("HOME", max_length=24)
    scoreboard_team_b: str = Field("AWAY", max_length=24)
    scoreboard_score_a: str = Field("0", max_length=8)
    scoreboard_score_b: str = Field("0", max_length=8)
    scoreboard_clock: str = Field("LIVE", max_length=20)
    recap_lang: str = Field("id", pattern=r"^(id|en)$")
    recap_voice: Optional[str] = None
    recap_duration: int = Field(60, ge=25, le=120)

    @field_validator("upload_filename")
    @classmethod
    def validate_upload_filename(cls, value: Optional[str]) -> Optional[str]:
        """Only accept the basename returned by the upload endpoint."""
        if value is not None and (
            not value or value in {".", ".."}
            or any(ch in value for ch in '/\\:\x00')
        ):
            raise ValueError("upload_filename must be a filename, not a path")
        return value


# ---------------------------------------------------------------------------
# Job Progress Event
# ---------------------------------------------------------------------------

class JobProgressEvent(BaseModel):
    """Single progress event for SSE streaming."""
    step: str
    step_number: int
    total_steps: int
    message: str
    percent: float = 0.0
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ---------------------------------------------------------------------------
# Clip Detail
# ---------------------------------------------------------------------------

class ClipDetail(BaseModel):
    """Metadata for a single rendered clip."""
    rank: int
    viral_score: Optional[int] = None
    title: Optional[str] = None
    title_en: Optional[str] = None
    filename: str
    duration: Optional[float] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    download_url: str
    thumbnail_url: Optional[str] = None
    metadata: dict = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Job Response
# ---------------------------------------------------------------------------

class CandidateClipReviewItem(BaseModel):
    """Editable candidate clip approved during Pre-Render Review."""
    rank: int = Field(..., ge=1)
    approved: bool = True
    title_indonesia: Optional[str] = None
    title_inggris: Optional[str] = None
    start_time: Optional[float] = Field(None, ge=0.0)
    end_time: Optional[float] = Field(None, gt=0.0)
    hook_template: Optional[HookTemplate] = None
    hook_template_text: Optional[str] = Field(None, max_length=160)
    hook_template_subtitle: Optional[str] = Field(None, max_length=160)
    hook_audio_sfx: Optional[HookAudioSfx] = None
    scoreboard_team_a: Optional[str] = Field(None, max_length=24)
    scoreboard_team_b: Optional[str] = Field(None, max_length=24)
    scoreboard_score_a: Optional[str] = Field(None, max_length=8)
    scoreboard_score_b: Optional[str] = Field(None, max_length=8)
    scoreboard_clock: Optional[str] = Field(None, max_length=20)


class JobReviewSubmitRequest(BaseModel):
    """Payload to approve/edit candidate clips and start rendering."""
    clips: list[CandidateClipReviewItem] = Field(..., min_length=1)


class ClipHookUpdateRequest(BaseModel):
    """Payload for Quick Hook Editor without a timeline."""
    template: HookTemplate = HookTemplate.QUOTE
    text: str = Field("", max_length=160)
    subtitle: str = Field("", max_length=160)
    audio_sfx: HookAudioSfx = HookAudioSfx.AUTO
    team_a: str = Field("HOME", max_length=24)
    team_b: str = Field("AWAY", max_length=24)
    score_a: str = Field("0", max_length=8)
    score_b: str = Field("0", max_length=8)
    clock: str = Field("LIVE", max_length=20)


class JobResponse(BaseModel):
    """Full job detail for API responses."""
    id: str
    status: JobStatus
    created_at: datetime
    updated_at: datetime
    url: Optional[str] = None
    upload_filename: Optional[str] = None
    source: SourcePlatform = SourcePlatform.YOUTUBE
    config: dict = Field(default_factory=dict)
    progress: Optional[JobProgressEvent] = None
    clips: list[ClipDetail] = Field(default_factory=list)
    candidate_clips: list[dict] = Field(default_factory=list)
    ai_meta: Optional[dict] = None
    error: Optional[str] = None
    cancel_requested: bool = False
    log: list[str] = Field(default_factory=list)


class JobListResponse(BaseModel):
    """Paginated job list."""
    jobs: list[JobResponse]
    total: int


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

class SettingsRequest(BaseModel):
    """Settings update payload."""
    google_api_key: Optional[str] = None
    pexels_api_key: Optional[str] = None
    hf_token: Optional[str] = None
    nvidia_api_key: Optional[str] = None
    # Defaults
    default_clips: Optional[int] = None
    default_ratio: Optional[AspectRatio] = None
    default_font_style: Optional[FontStyle] = None
    default_whisper_model: Optional[str] = None
    default_whisper_device: Optional[WhisperDevice] = None
    default_ai_provider: Optional[AIProvider] = None
    default_gemini_model: Optional[str] = None
    default_gemini_auto_fallback: Optional[bool] = None
    default_gemini_fallback_models: Optional[list[str]] = None


class SettingsResponse(BaseModel):
    """Current settings (keys are masked)."""
    youtube_cookies_set: bool = False
    youtube_cookies_uploaded: bool = False
    google_api_key_set: bool = False
    pexels_api_key_set: bool = False
    hf_token_set: bool = False
    nvidia_api_key_set: bool = False
    # vLLM endpoint and credentials are configured by the server operator only.
    vllm_api_key_set: bool = False
    vllm_model: str = ""
    local_max_tokens: int = 4096
    default_clips: int = 7
    default_ratio: str = "9:16"
    default_font_style: str = "HORMOZI"
    default_whisper_model: str = "small"
    default_whisper_device: str = "auto"
    default_ai_provider: str = "gemini"
    default_gemini_model: str = "gemini-4-hydrogen"
    default_gemini_auto_fallback: bool = True
    default_gemini_fallback_models: list[str] = Field(
        default_factory=lambda: ["gemini-3.8-flash", "gemini-3.6-flash"]
    )
    gpu_available: bool = False


class SystemHealthResponse(BaseModel):
    """System health check."""
    status: str = "ok"
    version: str
    gpu_available: bool
    ffmpeg_available: bool
    jobs_running: int
    jobs_queued: int
