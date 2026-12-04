import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import ReactTimeAgo from "react-time-ago";

export type PuzzleId = number & { readonly __brand: unique symbol };
export type HuntId = number & { readonly __brand: unique symbol };
export type AnswerId = number & { readonly __brand: unique symbol };
export type TagId = number & { readonly __brand: unique symbol };
export type VoiceRoomId = number & { readonly __brand: unique symbol };

export type PuzzleStatus =
  | "NEW"
  | "SOLVING"
  | "SOLVED"
  | "PENDING"
  | "STUCK"
  | "EXTRACTION";

// Matches Puzzle.Priority on the server: higher is more urgent.
export type PuzzlePriority = 1 | 2 | 3 | 4;

declare global {
  const CURRENT_HUNT_ID: HuntId;

  interface Window {
    FAVICON: string;
    LOGGED_IN_USER: string;
    // Just the name (LOGGED_IN_USER also has the email).
    LOGGED_IN_NAME: string;
    APP_SHORT_TITLE: string;
  }
}

export type Hunt = {
  id: HuntId | null;
  name: string | null;
  slug: string | null;
  has_drive: boolean;
  is_admin: boolean;
  puzzle_tags: PuzzleTag[];
  voice_rooms: VoiceRoom[];
  create_channel_by_default: boolean;
};

// Someone with the puzzle page open (realtime presence). `active` is false
// when all their tabs on it are hidden.
export interface Viewer {
  user_id: number;
  name: string;
  active: boolean;
}

// A shared Discord voice channel that puzzles can be assigned to.
export interface VoiceRoom {
  id: VoiceRoomId;
  name: string;
  invite_url: string;
  // The Discord voice channel, for occupancy (see voiceOccupancy).
  channel_id: string;
}

// A post in the team's Discord announcements channel.
export interface Announcement {
  id: number;
  hunt_id: number;
  author: { name: string; avatar_url: string };
  content: string;
  attachments: ChatAttachment[];
  embeds: ChatEmbed[];
  mentions: Record<string, string>;
  created_at: string;
  edited_at: string | null;
  deleted: boolean;
}

// A message in a puzzle's chat, mirrored with its Discord channel.
export interface ChatAttachment {
  url: string;
  filename: string;
  content_type: string;
  width: number | null;
  height: number | null;
}

export interface ChatEmbed {
  title: string;
  description: string;
  url: string;
  image?: string;
  fields: { name: string; value: string }[];
}

export interface ChatMessage {
  // Server id; optimistic copies use a negative id until the server answers.
  id: number;
  nonce: string;
  source: "discord" | "cardboard";
  status: "pending" | "sent" | "failed";
  discord_message_id: string | null;
  author: {
    name: string;
    avatar_url: string;
    user_id: number | null;
    is_bot: boolean;
  };
  content: string;
  attachments: ChatAttachment[];
  embeds: ChatEmbed[];
  // Discord user id -> display name, for <@id> mentions.
  mentions: Record<string, string>;
  pinned: boolean;
  created_at: string;
  edited_at: string | null;
  deleted: boolean;
}

export interface Puzzle {
  id: PuzzleId;
  hunt_id: HuntId;
  name: string;
  url: string;
  is_meta: boolean;
  notes: string;
  has_sheet: boolean;
  chat_room: ChatRoom | null;
  status: PuzzleStatus;
  priority: PuzzlePriority;
  tags: PuzzleTag[];
  guesses: PuzzleGuess[];
  metas: PuzzleId[];
  feeders: PuzzleId[];
  voice_room: VoiceRoomId | null;

  created_on: string;
  recent_editors: any[];
  top_editors: any[];
  last_edited_on: string | null;
}

// All the answers that are currently assigned to a given puzzle.
// If an answer is deleted, it won't be in this list.
// Should maybe be called 'answers' instead of 'guesses'?
export interface PuzzleGuess {
  id: AnswerId;
  puzzle_id: PuzzleId;
  text: string;
}

export interface PuzzleTag {
  id: TagId;
  name: string;
  color: string;
  is_meta: boolean;
  is_high_pri?: boolean;
  is_low_pri?: boolean;
}

export interface ChatRoom {
  service: string;
  name: string;

  text_channel_id?: string;
  text_channel_url?: string;
  audio_channel_id?: string;
  audio_channel_url?: string;
}

export interface PuzzleTableData extends Puzzle {
  subRows: PuzzleTableData[];
}

export interface PuzzleRow {
  id: string;
  parentId?: string;
  depth: number;
  original: Puzzle;
  subRows: PuzzleRow[];
}

// FontAwesome typing requires the 'icon' field to be one from an
// enumeration of predefined possible strings, which can create incompatibilities
// between different versions -- in other words, if the `fa-solid` set of
// icons exposes a string that a FontAwesome component doesn't know about, it'll
// complain because the type can't be cast, even if you never use the icon.
// Typing over a set of thousands of icons is ridiculous
// so we just ignore it for this component.
// TODO: re-enable typing for FontAwesomeIcon
export const TypeIgnoredFontAwesomeIcon = FontAwesomeIcon as any;
