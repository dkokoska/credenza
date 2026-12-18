from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class TripStatusResponse(BaseModel):
    google_places_configured: bool = False
    ticketmaster_configured: bool = False
    nps_configured: bool = False
    gemini_configured: bool = False
    home_city: str = ""
    home_airport: str = ""
    us_cities: List[Dict[str, Any]] = Field(default_factory=list)


class TripCreateRequest(BaseModel):
    name: str
    destination_city: str
    destination_state: Optional[str] = None
    home_city: Optional[str] = None
    home_airport: Optional[str] = None
    travel_mode: str = "both"
    travelers_group: str = "couple"
    start_date: str
    end_date: str
    budget_usd: float = Field(1500.0, ge=0.0)
    notes: str = ""
    status: str = "auto"
    trip_rating: Optional[int] = Field(None, ge=1, le=5)
    favorite_meal: str = ""
    favorite_memory: str = ""


class TripUpdateRequest(BaseModel):
    name: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    home_city: Optional[str] = None
    home_airport: Optional[str] = None
    travel_mode: Optional[str] = None
    budget_usd: Optional[float] = Field(None, ge=0.0)
    notes: Optional[str] = None
    status: Optional[str] = None
    trip_rating: Optional[int] = Field(None, ge=1, le=5)
    favorite_meal: Optional[str] = None
    favorite_memory: Optional[str] = None


class TripItemCreateRequest(BaseModel):
    day_number: int = Field(1, ge=1, le=30)
    category: str = "attraction"
    title: str
    start_time: str = ""
    end_time: str = ""
    venue_name: str = ""
    address: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    cost_usd: float = Field(0.0, ge=0.0)
    booking_status: str = "planned"
    confirmation_code: str = ""
    external_url: str = ""
    notes: str = ""


class TripItemUpdateRequest(BaseModel):
    day_number: Optional[int] = Field(None, ge=1, le=30)
    sort_order: Optional[int] = Field(None, ge=0)
    category: Optional[str] = None
    title: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    venue_name: Optional[str] = None
    address: Optional[str] = None
    cost_usd: Optional[float] = Field(None, ge=0.0)
    booking_status: Optional[str] = None
    confirmation_code: Optional[str] = None
    notes: Optional[str] = None


class TripItemRecord(BaseModel):
    id: int
    trip_id: int
    day_number: int
    sort_order: int
    category: str
    title: str
    start_time: str = ""
    end_time: str = ""
    venue_name: str = ""
    address: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    cost_usd: float = 0.0
    booking_status: str = "planned"
    confirmation_code: str = ""
    external_url: str = ""
    notes: str = ""
    created_at: str


class TripExpenseCreateRequest(BaseModel):
    category: str = "other"
    label: str
    amount_usd: float = Field(0.0, ge=0.0)
    is_booked: bool = False
    notes: str = ""


class TripExpenseUpdateRequest(BaseModel):
    is_booked: Optional[bool] = None
    amount_usd: Optional[float] = Field(None, ge=0.0)
    label: Optional[str] = None


class TripExpenseRecord(BaseModel):
    id: int
    trip_id: int
    category: str
    label: str
    amount_usd: float
    is_booked: bool
    notes: str = ""
    created_at: str


class TripPackingCreateRequest(BaseModel):
    category: str = "Essentials"
    item_name: str


class TripPackingUpdateRequest(BaseModel):
    is_packed: Optional[bool] = None


class TripPackingRecord(BaseModel):
    id: int
    trip_id: int
    category: str
    item_name: str
    is_packed: bool
    created_at: str


class TripSummaryRecord(BaseModel):
    id: int
    name: str
    destination_city: str
    destination_state: str
    dest_lat: float
    dest_lon: float
    dest_airport: str
    home_city: str
    home_airport: str
    travel_mode: str
    travelers_group: str
    start_date: str
    end_date: str
    budget_usd: float
    notes: str
    status: str = "auto"
    is_completed: bool = False
    trip_rating: Optional[int] = None
    favorite_meal: str = ""
    favorite_memory: str = ""
    item_count: int = 0
    total_expenses_usd: float = 0.0
    created_at: str
    updated_at: str


class TripDetailResponse(BaseModel):
    trip: TripSummaryRecord
    items: List[TripItemRecord] = Field(default_factory=list)
    expenses: List[TripExpenseRecord] = Field(default_factory=list)
    packing: List[TripPackingRecord] = Field(default_factory=list)


class OptimizeDayResponse(BaseModel):
    day_number: int
    ordered_ids: List[int]
    original_miles: float
    optimized_miles: float
    miles_saved: float


class TripOverviewResponse(BaseModel):
    trip_id: int
    weather: Dict[str, Any]
    home_drive_route: Optional[Dict[str, Any]] = None
    travel_links: Dict[str, str]
    city_guide: Dict[str, Any]
    day_routes: Dict[str, Dict[str, Any]] = Field(default_factory=dict)


class EventsSearchRequest(BaseModel):
    city: str = "Chicago"
    state: str = ""
    start_date: str
    end_date: str
    categories: Optional[List[str]] = None
    include_ai_shows: bool = True
    force: bool = False


class EventItem(BaseModel):
    event_id: str
    source: str
    category: str
    league: str
    title: str
    venue: str
    city: str
    state: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    date: str
    start_time: str = ""
    price_min: Optional[float] = None
    price_max: Optional[float] = None
    url: str = ""
    image_url: Optional[str] = None
    ticket_links: Dict[str, str] = Field(default_factory=dict)


class EventsSearchResponse(BaseModel):
    city: str
    start_date: str
    end_date: str
    ticketmaster_configured: bool = False
    gemini_entertainment_enabled: bool = False
    sources_used: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    city_ticket_links: Dict[str, str] = Field(default_factory=dict)
    events: List[EventItem] = Field(default_factory=list)


class PlacesSearchRequest(BaseModel):
    city: str
    state: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    category: str = "museum"
    query: str = ""
    force: bool = False


class PlaceItem(BaseModel):
    place_id: str
    source: str
    name: str
    category: str
    address: str
    lat: float
    lon: float
    rating: Optional[float] = None
    review_count: Optional[int] = None
    price_tier: str = ""
    hours_summary: str = ""
    summary: str = ""
    website: str = ""
    maps_url: str = ""
    photo_ref: str = ""
    attributes: List[str] = Field(default_factory=list)
    review_links: Dict[str, str] = Field(default_factory=dict)


class PlaceDetailRequest(BaseModel):
    place_id: str
    name: str = ""
    city: str = ""
    state: str = ""
    category: str = ""
    force: bool = False


class PlaceReviewItem(BaseModel):
    author: str = "Visitor"
    author_url: str = ""
    rating: Optional[float] = None
    relative_time: str = ""
    text: str = ""


class PlaceDetailResponse(BaseModel):
    place_id: str
    source: str = ""
    name: str
    address: str = ""
    phone: str = ""
    rating: Optional[float] = None
    review_count: Optional[int] = None
    price_tier: str = ""
    hours: List[str] = Field(default_factory=list)
    editorial_summary: str = ""
    review_summary_text: str = ""
    review_summary_uri: str = ""
    reviews: List[PlaceReviewItem] = Field(default_factory=list)
    photo_refs: List[str] = Field(default_factory=list)
    attributes: List[str] = Field(default_factory=list)
    website: str = ""
    maps_url: str = ""
    review_links: Dict[str, str] = Field(default_factory=dict)
    cached: bool = False


class PlaceReviewVerdictRequest(BaseModel):
    place_id: str = ""
    name: str
    city: str
    state: str = ""
    category: str = ""
    force: bool = False


class PlaceReviewVerdictResponse(BaseModel):
    name: str
    city: str
    verdict_headline: str
    worth_it_rating: str = "Solid Pick"
    consensus_summary: str = ""
    must_order_or_do: List[str] = Field(default_factory=list)
    best_time_to_visit: str = ""
    reservation_tip: str = ""
    watch_outs: List[str] = Field(default_factory=list)
    sources_cited: List[str] = Field(default_factory=list)
    review_links: Dict[str, str] = Field(default_factory=dict)
    model: str = ""
    cached: bool = False


class GuideSectionItem(BaseModel):
    heading: str
    content: str


class WikivoyageGuideResponse(BaseModel):
    title: str
    city: str
    state: str = ""
    source: str = "Wikivoyage"
    url: str = ""
    thumbnail_url: str = ""
    summary: str = ""
    sections: List[GuideSectionItem] = Field(default_factory=list)
    cached: bool = False


class ParkItem(BaseModel):
    park_code: str
    full_name: str
    states: str = ""
    country: str = "US"
    lat: Optional[float] = None
    lon: Optional[float] = None
    designation: str = "National Park"
    best_months: str = ""
    description: str = ""
    highlights: List[str] = Field(default_factory=list)
    alerts: List[Dict[str, str]] = Field(default_factory=list)
    entrance_fee: str = ""
    url: str = ""
    alltrails_url: str = ""


class ParksSearchResponse(BaseModel):
    source: str
    nps_configured: bool = False
    state_code: str = ""
    query: str = ""
    warnings: List[str] = Field(default_factory=list)
    parks: List[ParkItem] = Field(default_factory=list)


class TripDiscoverRequest(BaseModel):
    home_city: str = ""
    home_airport: str = ""
    travel_radius: str = "anywhere_na"
    vibes: List[str] = Field(default_factory=list)
    month: str = ""
    days: int = Field(3, ge=1, le=14)
    budget_usd: float = Field(1800.0, ge=100.0)
    custom_prompt: str = ""
    mode: str = "instant"
    force: bool = False


class TripPitchItem(BaseModel):
    id: str
    title: str
    destination_city: str
    destination_state: str = ""
    country: str = "US"
    lat: Optional[float] = None
    lon: Optional[float] = None
    airport: str = ""
    target_season: str = ""
    vibes: List[str] = Field(default_factory=list)
    est_days: int = 3
    est_budget_usd: float = 1500.0
    distance_miles: Optional[int] = None
    drive_hours: Optional[float] = None
    flight_note: str = ""
    hook: str = ""
    signature_eat: str = ""
    highlights: List[str] = Field(default_factory=list)
    travel_links: Dict[str, str] = Field(default_factory=dict)
    review_links: Dict[str, str] = Field(default_factory=dict)
    source: str = "catalog"


class TripDiscoverResponse(BaseModel):
    home_city: str = ""
    home_airport: str = ""
    mode_used: str = "instant"
    gemini_configured: bool = False
    suggestions: List[TripPitchItem] = Field(default_factory=list)
    seasonal_radar: List[Dict[str, Any]] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    cached: bool = False


class DraftTripFromIdeaRequest(BaseModel):
    name: str = ""
    destination_city: str
    destination_state: str = ""
    country: str = "US"
    lat: Optional[float] = None
    lon: Optional[float] = None
    airport: str = ""
    start_date: str
    end_date: str
    budget_usd: float = Field(1600.0, ge=0.0)
    vibes: List[str] = Field(default_factory=list)
    highlights: List[str] = Field(default_factory=list)
    hook: str = ""
    use_ai: bool = True


class TripIdeaCreateRequest(BaseModel):
    title: str
    destination_city: str
    destination_state: str = ""
    country: str = "US"
    lat: Optional[float] = None
    lon: Optional[float] = None
    airport: str = ""
    target_season: str = ""
    vibes: List[str] = Field(default_factory=list)
    est_days: int = Field(3, ge=1, le=21)
    est_budget_usd: float = Field(1500.0, ge=0.0)
    drive_hours: Optional[float] = None
    flight_note: str = ""
    hook: str = ""
    highlights: List[str] = Field(default_factory=list)
    notes: str = ""
    source: str = "discover"
    priority: str = "someday"
    pack_id: str = ""


class TripIdeaUpdateRequest(BaseModel):
    priority: Optional[str] = None
    target_season: Optional[str] = None
    est_days: Optional[int] = Field(None, ge=1, le=21)
    est_budget_usd: Optional[float] = Field(None, ge=0.0)
    notes: Optional[str] = None
    hook: Optional[str] = None


class TripIdeaRecord(BaseModel):
    id: int
    title: str
    destination_city: str
    destination_state: str = ""
    country: str = "US"
    lat: Optional[float] = None
    lon: Optional[float] = None
    airport: str = ""
    target_season: str = ""
    vibes: List[str] = Field(default_factory=list)
    est_days: int = 3
    est_budget_usd: float = 1500.0
    drive_hours: Optional[float] = None
    flight_note: str = ""
    hook: str = ""
    highlights: List[str] = Field(default_factory=list)
    notes: str = ""
    source: str = "discover"
    priority: str = "someday"
    pack_id: str = ""
    created_at: str


class SavedPlaceCreateRequest(BaseModel):
    place_id: str = ""
    name: str
    category: str = "attraction"
    destination_city: str = ""
    destination_state: str = ""
    address: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    price_tier: str = ""
    summary: str = ""
    website: str = ""
    maps_url: str = ""
    review_links: Dict[str, str] = Field(default_factory=dict)
    notes: str = ""


class SavedPlaceRecord(BaseModel):
    id: int
    place_id: str = ""
    name: str
    category: str = "attraction"
    destination_city: str = ""
    destination_state: str = ""
    address: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    price_tier: str = ""
    summary: str = ""
    website: str = ""
    maps_url: str = ""
    review_links: Dict[str, str] = Field(default_factory=dict)
    notes: str = ""
    created_at: str


class TripBucketResponse(BaseModel):
    ideas: List[TripIdeaRecord] = Field(default_factory=list)
    places: List[SavedPlaceRecord] = Field(default_factory=list)


class BucketPackInfo(BaseModel):
    id: str
    name: str
    description: str
    idea_count: int = 0
    place_count: int = 0
    already_added_ideas: int = 0
    preview_cities: List[str] = Field(default_factory=list)


class BucketPackApplyResponse(BaseModel):
    pack_id: str
    pack_name: str
    ideas_added: int = 0
    places_added: int = 0
    skipped: int = 0


class BucketGenerateRequest(BaseModel):
    prompt: str = ""
    count: int = Field(5, ge=2, le=8)


class BucketGeneratedPlace(BaseModel):
    name: str
    category: str = "dining"
    destination_city: str
    destination_state: str = ""
    price_tier: str = ""
    summary: str = ""
    review_links: Dict[str, str] = Field(default_factory=dict)


class BucketGenerateResponse(BaseModel):
    prompt_used: str
    excluded_cities: List[str] = Field(default_factory=list)
    ideas: List[Dict[str, Any]] = Field(default_factory=list)
    places: List[BucketGeneratedPlace] = Field(default_factory=list)
    model: str = ""


class ScrapbookLogRequest(BaseModel):
    name: str = ""
    destination_city: str
    destination_state: str = ""
    start_date: str = ""
    end_date: str = ""
    month_year: str = ""
    trip_rating: Optional[int] = Field(None, ge=1, le=5)
    favorite_meal: str = ""
    favorite_memory: str = ""
    notes: str = ""
    budget_usd: float = Field(0.0, ge=0.0)


class ScrapbookImportRequest(BaseModel):
    raw_text: str


class ScrapbookImportResponse(BaseModel):
    created: List[TripSummaryRecord] = Field(default_factory=list)
    skipped: List[str] = Field(default_factory=list)


class PlacesSearchResponse(BaseModel):
    city: str
    category: str
    source_used: str
    google_places_configured: bool = False
    warnings: List[str] = Field(default_factory=list)
    places: List[PlaceItem] = Field(default_factory=list)


class ParsedBookingItem(BaseModel):
    title: str
    category: str
    date: str = ""
    start_time: str = ""
    end_time: str = ""
    venue_name: str = ""
    address: str = ""
    confirmation_code: str = ""
    cost_usd: float = 0.0
    notes: str = ""


class BookingImportResponse(BaseModel):
    summary: str
    bookings: List[ParsedBookingItem] = Field(default_factory=list)


class TripAgentToolStep(BaseModel):
    tool: str
    status: str
    summary: str
    duration_ms: float


class TripAgentSuggestedStop(BaseModel):
    title: str
    category: str
    venue_name: str = ""
    address: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    date: str = ""
    rating: Optional[float] = None
    price_tier: str = ""
    external_url: str = ""
    source: str = ""


class TripAgentMessageRecord(BaseModel):
    id: int
    thread_id: int
    role: str
    content: str
    tool_steps: List[TripAgentToolStep] = Field(default_factory=list)
    suggested_stops: List[TripAgentSuggestedStop] = Field(default_factory=list)
    model: str = ""
    created_at: str


class TripAgentThreadSummary(BaseModel):
    id: int
    trip_id: Optional[int] = None
    title: str
    message_count: int = 0
    created_at: str
    updated_at: str


class TripAgentThreadDetailResponse(BaseModel):
    thread: TripAgentThreadSummary
    messages: List[TripAgentMessageRecord] = Field(default_factory=list)


class TripAgentChatRequest(BaseModel):
    message: str
    thread_id: Optional[int] = None
    trip_id: Optional[int] = None


class TripAgentChatResponse(BaseModel):
    thread: TripAgentThreadSummary
    message: TripAgentMessageRecord


class CreateTripFromAgentMessageRequest(BaseModel):
    name: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    budget_usd: Optional[float] = Field(None, ge=0.0)
