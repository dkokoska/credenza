export type HiFiRadioGenre =
  | "Eclectic"
  | "Ambient"
  | "Rock"
  | "Jazz"
  | "Indie"
  | "Global"
  | "Classical";

export type HiFiRadioFilter = "All" | "Favorites" | HiFiRadioGenre;

export interface HiFiRadioStation {
  id: string;
  name: string;
  shortName: string;
  genre: HiFiRadioGenre;
  bitrateLabel: string;
  streamUrl: string;
  fallbackUrl?: string;
  fallbackLabel?: string;
  description: string;
  website: string;
  hasNowPlaying?: boolean;
}

export const HIFI_RADIO_GENRES: readonly HiFiRadioFilter[] = [
  "All",
  "Favorites",
  "Eclectic",
  "Ambient",
  "Rock",
  "Jazz",
  "Indie",
  "Global",
  "Classical",
] as const;

export const HIFI_RADIO_STATIONS: HiFiRadioStation[] = [
  {
    id: "rp-main",
    name: "Radio Paradise — Main Mix",
    shortName: "RP Main",
    genre: "Eclectic",
    bitrateLabel: "FLAC Lossless / 320k AAC",
    streamUrl: "https://stream.radioparadise.com/flac",
    fallbackUrl: "https://stream.radioparadise.com/aac-320",
    fallbackLabel: "320k AAC",
    description: "Listener-supported, zero-ad audiophile eclectic mix curated by humans in California.",
    website: "https://radioparadise.com",
    hasNowPlaying: true,
  },
  {
    id: "rp-mellow",
    name: "Radio Paradise — Mellow Mix",
    shortName: "RP Mellow",
    genre: "Eclectic",
    bitrateLabel: "320k AAC",
    streamUrl: "https://stream.radioparadise.com/mellow-320",
    description: "Downtempo, acoustic, ambient-leaning late-night headphone stream.",
    website: "https://radioparadise.com",
    hasNowPlaying: true,
  },
  {
    id: "rp-rock",
    name: "Radio Paradise — Rock Mix",
    shortName: "RP Rock",
    genre: "Rock",
    bitrateLabel: "320k AAC",
    streamUrl: "https://stream.radioparadise.com/rock-320",
    description: "Modern & classic guitar-driven rock with deep album cuts and zero commercials.",
    website: "https://radioparadise.com",
    hasNowPlaying: true,
  },
  {
    id: "rp-global",
    name: "Radio Paradise — Global Mix",
    shortName: "RP Global",
    genre: "Global",
    bitrateLabel: "320k AAC",
    streamUrl: "https://stream.radioparadise.com/global-320",
    description: "World rhythms, Afrobeat, dub, and international grooves curated for high resolution.",
    website: "https://radioparadise.com",
    hasNowPlaying: true,
  },
  {
    id: "somafm-groovesalad",
    name: "SomaFM — Groove Salad",
    shortName: "Groove Salad",
    genre: "Ambient",
    bitrateLabel: "256k MP3",
    streamUrl: "https://ice2.somafm.com/groovesalad-256-mp3",
    description: "Iconic SF downtempo/ambient beats for coding, writing, and late-night desk listening.",
    website: "https://somafm.com/groovesalad/",
    hasNowPlaying: true,
  },
  {
    id: "somafm-dronezone",
    name: "SomaFM — Drone Zone",
    shortName: "Drone Zone",
    genre: "Ambient",
    bitrateLabel: "256k MP3",
    streamUrl: "https://ice2.somafm.com/dronezone-256-mp3",
    description: "Deep atmospheric textures with minimal beats — incredible open-back spatial test.",
    website: "https://somafm.com/dronezone/",
    hasNowPlaying: true,
  },
  {
    id: "somafm-lush",
    name: "SomaFM — Lush",
    shortName: "Lush",
    genre: "Ambient",
    bitrateLabel: "128k MP3",
    streamUrl: "https://ice2.somafm.com/lush-128-mp3",
    description: "Sensuous female vocals, dream pop, and mellow electronic production.",
    website: "https://somafm.com/lush/",
    hasNowPlaying: true,
  },
  {
    id: "somafm-secretagent",
    name: "SomaFM — Secret Agent",
    shortName: "Secret Agent",
    genre: "Jazz",
    bitrateLabel: "128k MP3",
    streamUrl: "https://ice2.somafm.com/secretagent-128-mp3",
    description: "Spy-movie brass, surf guitar, retro espionage jazz, and lounge grooves.",
    website: "https://somafm.com/secretagent/",
    hasNowPlaying: true,
  },
  {
    id: "somafm-defcon",
    name: "SomaFM — DEF CON Radio",
    shortName: "DEF CON",
    genre: "Ambient",
    bitrateLabel: "256k MP3",
    streamUrl: "https://ice2.somafm.com/defcon-256-mp3",
    description: "Synthwave, dark techno, and hacker-conference ambient electronics.",
    website: "https://somafm.com/defcon/",
    hasNowPlaying: true,
  },
  {
    id: "kexp",
    name: "KEXP 90.3 FM Seattle",
    shortName: "KEXP",
    genre: "Indie",
    bitrateLabel: "160k AAC",
    streamUrl: "https://kexp.streamguys1.com/kexp160.aac",
    description: "Beloved listener-supported indie, post-punk, soul, and live in-studio sessions.",
    website: "https://www.kexp.org",
  },
  {
    id: "nts-1",
    name: "NTS Radio — Channel 1",
    shortName: "NTS 1",
    genre: "Eclectic",
    bitrateLabel: "Stream",
    streamUrl: "https://stream-relay-geo.ntslive.net/stream",
    description: "London underground live DJs spanning jazz, ambient, post-punk, and electronic cuts.",
    website: "https://www.nts.live",
  },
  {
    id: "nts-2",
    name: "NTS Radio — Channel 2",
    shortName: "NTS 2",
    genre: "Global",
    bitrateLabel: "Stream",
    streamUrl: "https://stream-relay-geo.ntslive.net/stream2",
    description: "Second live London studio feed — deeper crates, dub, experimental & soul.",
    website: "https://www.nts.live",
  },
  {
    id: "fip",
    name: "FIP — Radio France",
    shortName: "FIP",
    genre: "Eclectic",
    bitrateLabel: "192k AAC Hi-Fi",
    streamUrl: "https://icecast.radiofrance.fr/fip-hifi.aac",
    description: "Legendary ad-free French public radio blending jazz, funk, film scores, and indie.",
    website: "https://www.radiofrance.fr/fip",
  },
  {
    id: "fip-jazz",
    name: "FIP Jazz — Radio France",
    shortName: "FIP Jazz",
    genre: "Jazz",
    bitrateLabel: "192k AAC Hi-Fi",
    streamUrl: "https://icecast.radiofrance.fr/fipjazz-hifi.aac",
    description: "Crisp 192k AAC jazz stream spanning bebop, modern modal, and spiritual jazz.",
    website: "https://www.radiofrance.fr/fip/radio-jazz",
  },
  {
    id: "kusc",
    name: "Classical KUSC (LA)",
    shortName: "KUSC",
    genre: "Classical",
    bitrateLabel: "96k AAC+",
    streamUrl: "https://playerservices.streamtheworld.com/api/livestream-redirect/KUSCAAC96.aac",
    description: "Dynamic orchestral, chamber, and solo piano broadcasts for relaxed reference listening.",
    website: "https://www.kusc.org",
  },
];
