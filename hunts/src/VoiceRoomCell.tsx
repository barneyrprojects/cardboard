import React from "react";
import { Badge, Dropdown } from "react-bootstrap";
import { useTranslation } from "react-i18next";

import { AlertWindowType } from "./alertSlice";
import type { VoiceRoomFilter } from "./filterSlice";
import type { PuzzleRow, VoiceRoom } from "./types";
import { useStore } from "./store";

const NO_ROOM_KEY = "none";

// Discord blurple, so the pill reads as "Discord voice".
const VOICE_PILL_COLOR = "#5865f2";

export function VoiceRoomPill({ room }: { room: VoiceRoom }) {
  const pill = (
    <Badge
      pill
      bg=""
      style={{ backgroundColor: VOICE_PILL_COLOR, color: "#ffffff" }}
    >
      🔊 {room.name}
    </Badge>
  );
  if (!room.invite_url) {
    return pill;
  }
  return (
    <a
      href={room.invite_url}
      target="_blank"
      rel="noopener noreferrer"
      title={room.invite_url}
      onClick={(e) => e.stopPropagation()}
    >
      {pill}
    </a>
  );
}

const ALL_ROOMS_KEY = "all";

// Header dropdown: show puzzles in one voice room, or in none.
export function VoiceRoomFilterDropdown() {
  const { t } = useTranslation();
  const voiceRooms = useStore((store) => store.huntSlice.hunt.voice_rooms);
  const { voiceRoomFilter, setVoiceRoomFilter } = useStore(
    (store) => store.filterSlice
  );

  if (voiceRooms.length === 0) {
    return null;
  }

  const label =
    voiceRoomFilter === "all"
      ? t("filter-all")
      : voiceRoomFilter === "none"
      ? t("voice-room-none")
      : voiceRooms.find((room) => room.id === voiceRoomFilter)?.name ??
        t("filter-all");

  return (
    <Dropdown
      onSelect={(key: string | null) => {
        if (key === null) {
          return;
        }
        const value: VoiceRoomFilter =
          key === ALL_ROOMS_KEY || key === NO_ROOM_KEY
            ? key
            : (Number(key) as VoiceRoom["id"]);
        setVoiceRoomFilter(value);
      }}
    >
      <Dropdown.Toggle as="button" className="cb-filter-dd-toggle">
        {t("filter-voice")} {label}
      </Dropdown.Toggle>
      <Dropdown.Menu>
        <Dropdown.Item
          eventKey={ALL_ROOMS_KEY}
          active={voiceRoomFilter === "all"}
        >
          {t("filter-all")}
        </Dropdown.Item>
        {voiceRooms.map((room) => (
          <Dropdown.Item
            eventKey={String(room.id)}
            key={room.id}
            active={voiceRoomFilter === room.id}
          >
            🔊 {room.name}
          </Dropdown.Item>
        ))}
        <Dropdown.Item
          eventKey={NO_ROOM_KEY}
          active={voiceRoomFilter === "none"}
        >
          {t("voice-room-none")}
        </Dropdown.Item>
      </Dropdown.Menu>
    </Dropdown>
  );
}

export default function VoiceRoomCell({ row }: { row: PuzzleRow }) {
  const { t } = useTranslation();
  const voiceRooms = useStore((store) => store.huntSlice.hunt.voice_rooms);
  const updatePuzzle = useStore((store) => store.puzzlesSlice.updatePuzzle);
  const showAlert = useStore((store) => store.alertSlice.showAlert);

  if (voiceRooms.length === 0) {
    return null;
  }

  const currentId = row.original.voice_room;
  const current = voiceRooms.find((room) => room.id === currentId);

  const choose = (key: string | null) => {
    if (key === null) {
      return;
    }
    const newId = key === NO_ROOM_KEY ? null : Number(key);
    if (newId === (currentId ?? null)) {
      return;
    }
    updatePuzzle(row.original.id, {
      voice_room: newId as VoiceRoom["id"] | null,
    }).catch((e: Error) => showAlert(AlertWindowType.DANGER, e.message));
  };

  return (
    <div className="d-flex align-items-center gap-1">
      {current ? <VoiceRoomPill room={current} /> : null}
      <Dropdown onSelect={choose}>
        <Dropdown.Toggle
          as="button"
          className="cb-filter-dd-toggle text-body-secondary small"
          id={`voice-room-dropdown-${row.id}`}
          title={t("voice-room-choose")}
        >
          {current ? "" : t("voice-room-none-short")}
        </Dropdown.Toggle>
        <Dropdown.Menu>
          {voiceRooms.map((room) => (
            <Dropdown.Item
              eventKey={String(room.id)}
              key={room.id}
              active={room.id === currentId}
            >
              🔊 {room.name}
            </Dropdown.Item>
          ))}
          <Dropdown.Divider />
          <Dropdown.Item eventKey={NO_ROOM_KEY} active={!current}>
            {t("voice-room-none")}
          </Dropdown.Item>
        </Dropdown.Menu>
      </Dropdown>
    </div>
  );
}
