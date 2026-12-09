from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class TripStatusResponse(BaseModel):
    google_places_configured: bool = False
    ticketmaster_configured: bool = False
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


class TripUpdateRequest(BaseModel):
    name: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    home_city: Optional[str] = None
    home_airport: Optional[str] = None
    travel_mode: Optional[str] = None
    budget_usd: Optional[float] = Field(None, ge=0.0)
    notes: Optional[str] = None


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
