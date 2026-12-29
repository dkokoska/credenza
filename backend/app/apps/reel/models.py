from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ReelStatusResponse(BaseModel):
    has_api_key: bool
    api_key_masked: str = ""
    api_key_source: str = "none"
    has_oauth_client: bool
    oauth_client_id_masked: str = ""
    oauth_redirect_uri: str
    oauth_connected: bool
    oauth_account_title: Optional[str] = None
    oauth_account_handle: Optional[str] = None
    oauth_account_id: Optional[str] = None
    sponsorblock_enabled: bool = True
    sponsorblock_categories: List[str] = Field(default_factory=list)
    hide_shorts_default: bool = True
    include_credenza_channels: bool = False
    last_feed_sync_at: Optional[str] = None
    last_oauth_sync_at: Optional[str] = None
    quota_date: str
    quota_used_today: int
    quota_daily_limit: int
    quota_remaining: int
    folder_count: int = 0
    channel_count: int = 0
    video_count: int = 0
    unwatched_count: int = 0
    queue_count: int = 0
    brief_count: int = 0


class ReelSettingsUpdate(BaseModel):
    api_key: Optional[str] = None
    clear_api_key: bool = False
    oauth_client_id: Optional[str] = None
    oauth_client_secret: Optional[str] = None
    clear_oauth_client: bool = False
    oauth_redirect_uri: Optional[str] = None
    sponsorblock_enabled: Optional[bool] = None
    sponsorblock_categories: Optional[List[str]] = None
    hide_shorts_default: Optional[bool] = None
    include_credenza_channels: Optional[bool] = None
    quota_daily_limit: Optional[int] = Field(default=None, ge=100, le=1000000)


class ReelOAuthUrlResponse(BaseModel):
    auth_url: str
    redirect_uri: str
    state: str


class ReelOAuthExchangeRequest(BaseModel):
    code_or_url: str
    redirect_uri: Optional[str] = None


class ReelFolderCreate(BaseModel):
    name: str
    color: str = "rose"


class ReelFolderUpdate(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    sort_order: Optional[int] = None


class ReelFolderItem(BaseModel):
    id: int
    name: str
    color: str
    sort_order: int
    created_at: str
    channel_count: int = 0
    unwatched_count: int = 0


class ReelChannelCreate(BaseModel):
    channel_input: str
    folder_id: Optional[int] = None
    subscribe_on_youtube: bool = False


class ReelChannelUpdate(BaseModel):
    folder_id: Optional[int] = None
    clear_folder: bool = False
    enabled: Optional[bool] = None


class ReelChannelItem(BaseModel):
    channel_id: str
    title: str
    handle: Optional[str] = None
    thumbnail_url: Optional[str] = None
    description: Optional[str] = None
    folder_id: Optional[int] = None
    folder_name: Optional[str] = None
    folder_color: Optional[str] = None
    source: str = "manual"
    oauth_subscription_id: Optional[str] = None
    enabled: bool = True
    added_at: str = ""
    last_fetched_at: Optional[str] = None
    video_count: int = 0
    is_credenza_virtual: bool = False
    credenza_apps: Optional[List[str]] = None


class ReelCsvImportRequest(BaseModel):
    csv_text: str
    folder_id: Optional[int] = None


class ReelVideoItem(BaseModel):
    video_id: str
    channel_id: str = ""
    channel_title: str = "YouTube"
    title: str
    description: Optional[str] = None
    thumbnail_url: str
    published_at: Optional[str] = None
    duration_sec: Optional[int] = None
    is_short: bool = False
    live_status: str = "none"
    view_count: Optional[int] = None
    like_count: Optional[int] = None
    enriched_at: Optional[str] = None
    folder_id: Optional[int] = None
    folder_name: Optional[str] = None
    folder_color: Optional[str] = None
    credenza_apps: Optional[List[str]] = None
    position_sec: float = 0.0
    watched: bool = False
    watched_at: Optional[str] = None
    last_played_at: Optional[str] = None
    rating: str = "none"
    in_queue: bool = False
    has_brief: bool = False


class ReelFeedResponse(BaseModel):
    items: List[ReelVideoItem]
    total: int
    limit: int
    offset: int
    last_feed_sync_at: Optional[str] = None
    enriched_count: int = 0
    sync_errors: List[str] = Field(default_factory=list)


class ReelVideoChapter(BaseModel):
    start_sec: int
    time_label: str
    title: str


class ReelVideoDetailResponse(ReelVideoItem):
    chapters: List[ReelVideoChapter] = Field(default_factory=list)
    is_subscribed: bool = False
    oauth_subscription_id: Optional[str] = None


class ReelVideoStateUpdate(BaseModel):
    position_sec: Optional[float] = Field(default=None, ge=0)
    duration_sec: Optional[int] = Field(default=None, ge=0)
    watched: Optional[bool] = None
    touch_played: bool = False


class ReelVideoRateRequest(BaseModel):
    rating: str = Field(pattern="^(like|dislike|none)$")


class ReelQueueAddRequest(BaseModel):
    video_id: str
    title: Optional[str] = None
    channel_id: Optional[str] = None
    channel_title: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_sec: Optional[int] = None


class ReelQueueReorderRequest(BaseModel):
    video_ids: List[str]


class ReelQueueItem(BaseModel):
    id: int
    video_id: str
    title: str
    channel_id: Optional[str] = None
    channel_title: str
    thumbnail_url: Optional[str] = None
    duration_sec: Optional[int] = None
    position: int
    added_at: str
    position_sec: float = 0.0
    watched: bool = False


class ReelTranscriptSegment(BaseModel):
    start: float
    duration: float
    text: str


class ReelTranscriptResponse(BaseModel):
    video_id: str
    language: Optional[str] = None
    segments: List[ReelTranscriptSegment] = Field(default_factory=list)
    chapters: List[ReelVideoChapter] = Field(default_factory=list)
    available: bool = True
    error: Optional[str] = None
    cached: bool = False


class ReelSponsorSegment(BaseModel):
    uuid: str = ""
    category: str
    action_type: str = "skip"
    start_sec: float
    end_sec: float
    video_duration: Optional[float] = None


class ReelSponsorBlockResponse(BaseModel):
    video_id: str
    segments: List[ReelSponsorSegment] = Field(default_factory=list)
    cached: bool = False


class ReelAiBriefChapter(BaseModel):
    time: str
    title: str
    note: str = ""


class ReelAiBriefResponse(BaseModel):
    video_id: str
    title: str
    channel_title: str = "YouTube"
    thumbnail_url: Optional[str] = None
    duration_sec: Optional[int] = None
    summary: str
    takeaways: List[str] = Field(default_factory=list)
    chapters: List[ReelAiBriefChapter] = Field(default_factory=list)
    model_used: str = ""
    created_at: str
    cached: bool = False


class ReelCommentItem(BaseModel):
    comment_id: str
    author_name: str
    author_avatar: Optional[str] = None
    text: str
    like_count: int = 0
    published_at: Optional[str] = None
    reply_count: int = 0


class ReelCommentsResponse(BaseModel):
    video_id: str
    items: List[ReelCommentItem] = Field(default_factory=list)
    disabled: bool = False
    requires_api_key: bool = False
    error: Optional[str] = None


class ReelSearchItem(BaseModel):
    kind: str  # video | channel | playlist
    id: str
    title: str
    description: str = ""
    channel_id: Optional[str] = None
    channel_title: str = ""
    thumbnail_url: str = ""
    published_at: Optional[str] = None
    duration_sec: Optional[int] = None
    is_short: bool = False
    live_status: str = "none"
    view_count: Optional[int] = None
    is_subscribed: bool = False
    in_queue: bool = False
    watched: bool = False


class ReelSearchResponse(BaseModel):
    query: str
    items: List[ReelSearchItem] = Field(default_factory=list)
    next_page_token: Optional[str] = None
    total_results: Optional[int] = None
    requires_api_key: bool = False


class ReelPlaylistItem(BaseModel):
    playlist_id: str
    title: str
    description: str = ""
    thumbnail_url: str = ""
    item_count: int = 0
    privacy_status: str = "private"
    channel_title: str = ""
    updated_at: Optional[str] = None


class ReelPlaylistVideoItem(BaseModel):
    playlist_item_id: str
    video_id: str
    title: str
    channel_id: str = ""
    channel_title: str = ""
    thumbnail_url: str = ""
    published_at: Optional[str] = None
    duration_sec: Optional[int] = None
    is_short: bool = False
    view_count: Optional[int] = None
    position: int = 0
    in_queue: bool = False
    watched: bool = False


class ReelPlaylistItemsResponse(BaseModel):
    playlist_id: str
    items: List[ReelPlaylistVideoItem] = Field(default_factory=list)
    next_page_token: Optional[str] = None


class ReelPlaylistAddRequest(BaseModel):
    video_id: str


class ReelResolveUrlRequest(BaseModel):
    url: str


class ReelResolveUrlResponse(BaseModel):
    kind: str  # video | playlist | channel
    id: str
    title: str
    channel_id: Optional[str] = None
    channel_title: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_sec: Optional[int] = None
    handle: Optional[str] = None
    raw_url: str


class ReelAiBriefRequest(BaseModel):
    force: bool = False


class ReelSavedQueryCreate(BaseModel):
    label: Optional[str] = None
    query: str


class ReelSavedQueryItem(BaseModel):
    id: int
    label: str
    query: str
    created_at: str


class ReelTranscriptSearchHit(BaseModel):
    video_id: str
    title: str
    channel_title: str = "YouTube"
    thumbnail_url: str
    start_sec: float
    time_label: str
    snippet: str


class ReelLocalSearchResponse(BaseModel):
    query: str
    videos: List[ReelVideoItem] = Field(default_factory=list)
    channels: List[ReelChannelItem] = Field(default_factory=list)
    briefs: List[ReelAiBriefResponse] = Field(default_factory=list)
    transcript_hits: List[ReelTranscriptSearchHit] = Field(default_factory=list)


class ReelTopicHubShelf(BaseModel):
    folder_id: str
    name: str
    color: str = "rose"
    unwatched_count: int = 0
    total: int = 0
    videos: List[ReelVideoItem] = Field(default_factory=list)


class ReelTopicHubsResponse(BaseModel):
    shelves: List[ReelTopicHubShelf] = Field(default_factory=list)


class ReelAutoCategorizeRequest(BaseModel):
    only_unfiled: bool = True
    include_credenza: Optional[bool] = None


class ReelAutoCategorizeFolderSummary(BaseModel):
    name: str
    color: str = "rose"
    count: int = 0


class ReelAutoCategorizeAssignment(BaseModel):
    channel_id: str
    channel_title: str = ""
    folder: str


class ReelAutoCategorizeProposal(BaseModel):
    folders: List[ReelAutoCategorizeFolderSummary] = Field(default_factory=list)
    assignments: List[ReelAutoCategorizeAssignment] = Field(default_factory=list)
    model_used: str = ""
    total_channels: int = 0


class ReelApplyCategorizationRequest(BaseModel):
    assignments: List[ReelAutoCategorizeAssignment] = Field(default_factory=list)
