import Cookies from "js-cookie";

import { AnswerId, HuntId, PuzzleId, TagId } from "./types";

const API_PREFIX = "/api/v1";

function handleErrors(response: Response) {
  if (!response.ok) {
    return response.json().then(
      (json) => {
        if (json.detail) {
          throw new Error(json.detail);
        } else if (json.non_field_errors) {
          throw new Error(json.non_field_errors[0]);
        } else {
          throw new Error(JSON.stringify(json));
        }
      },
      () => {
        throw new Error("An unknown error occurred.");
      }
    );
  }
  return response.json();
}

function getPuzzleChat(puzzleId: PuzzleId) {
  return fetch(`${API_PREFIX}/puzzles/${puzzleId}/chat`).then(handleErrors);
}

function sendPuzzleChat(puzzleId: PuzzleId, content: string, nonce: string) {
  return fetch(`${API_PREFIX}/puzzles/${puzzleId}/chat`, {
    method: "POST",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ content, nonce }),
  }).then(handleErrors);
}

function getPuzzleChatMessage(puzzleId: PuzzleId, messageId: number) {
  return fetch(`${API_PREFIX}/puzzles/${puzzleId}/chat/${messageId}`).then(
    handleErrors
  );
}

// Resolves to the message either way: re-queued (200), or already sent /
// not retryable yet (409, with its current state).
function retryPuzzleChat(puzzleId: PuzzleId, messageId: number) {
  return fetch(`${API_PREFIX}/puzzles/${puzzleId}/chat/${messageId}/retry`, {
    method: "POST",
    headers: { "X-CSRFToken": Cookies.get("csrftoken")! },
  }).then((response) =>
    response.status === 409 ? response.json() : handleErrors(response)
  );
}

function getAnswerQueue(huntId: HuntId) {
  return fetch(`${API_PREFIX}/hunts/${huntId}/answer_queue`).then(handleErrors);
}

function getAnnouncements(huntId: HuntId) {
  return fetch(`${API_PREFIX}/hunts/${huntId}/announcements`).then(
    handleErrors
  );
}

function markAnnouncementsRead(huntId: HuntId, upToId: number) {
  return fetch(`${API_PREFIX}/hunts/${huntId}/announcements`, {
    method: "POST",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ up_to_id: upToId }),
  }).then(handleErrors);
}

function getPuzzles(huntId: HuntId) {
  const puzzlesApiUrl = `${API_PREFIX}/hunts/${huntId}/puzzles`;
  return fetch(puzzlesApiUrl).then(handleErrors);
}

function addPuzzle(
  huntId: HuntId,
  data: {
    name: string;
    url: string;
    is_meta: boolean;
    create_channels: boolean;
    assigned_meta: string;
  }
) {
  const puzzlesApiUrl = `${API_PREFIX}/hunts/${huntId}/puzzles`;
  return fetch(puzzlesApiUrl, {
    method: "POST",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(data),
  }).then(handleErrors);
}

function deletePuzzle(huntId: HuntId, puzzleId: PuzzleId) {
  const puzzleApiUrl = `${API_PREFIX}/hunts/${huntId}/puzzles/${puzzleId}`;
  return fetch(puzzleApiUrl, {
    method: "DELETE",
    headers: { "X-CSRFToken": Cookies.get("csrftoken")! },
  }).then(handleErrors);
}

function updatePuzzle(
  huntId: HuntId,
  puzzleId: PuzzleId,
  data: {
    name?: string;
    url?: string;
    is_meta?: boolean;
    create_channels?: boolean;
    status?: string;
    priority?: number;
    voice_room?: number | null;
  }
) {
  const puzzleApiUrl = `${API_PREFIX}/hunts/${huntId}/puzzles/${puzzleId}`;
  return fetch(puzzleApiUrl, {
    method: "PATCH",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(data),
  }).then(handleErrors);
}

function addAnswer(puzzleId: PuzzleId, data: { text: string }) {
  const answerApiUrl = `${API_PREFIX}/puzzles/${puzzleId}/answers`;
  return fetch(answerApiUrl, {
    method: "POST",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(data),
  }).then(handleErrors);
}

function deleteAnswer(puzzleId: PuzzleId, answerId: AnswerId) {
  const answerApiUrl = `${API_PREFIX}/puzzles/${puzzleId}/answers/${answerId}`;
  return fetch(answerApiUrl, {
    method: "DELETE",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
    },
  }).then(handleErrors);
}

function editAnswer(
  puzzleId: PuzzleId,
  answerId: AnswerId,
  data: { text: string }
) {
  const answerApiUrl = `${API_PREFIX}/puzzles/${puzzleId}/answers/${answerId}`;
  return fetch(answerApiUrl, {
    method: "PATCH",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(data),
  }).then(handleErrors);
}

function editNotes(puzzleId: PuzzleId, data: { text: string }) {
  const notesApiUrl = `${API_PREFIX}/puzzles/${puzzleId}/notes`;
  return fetch(notesApiUrl, {
    method: "POST",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(data),
  }).then(handleErrors);
}

function getHunt(huntId: HuntId) {
  const huntApiUrl = `${API_PREFIX}/hunts/${huntId}`;
  return fetch(huntApiUrl).then(handleErrors);
}

function deletePuzzleTag(puzzleId: PuzzleId, tagId: TagId) {
  const tagApiUrl = `${API_PREFIX}/puzzles/${puzzleId}/tags/${tagId}`;
  return fetch(tagApiUrl, {
    method: "DELETE",
    headers: { "X-CSRFToken": Cookies.get("csrftoken")! },
  }).then(handleErrors);
}

function addPuzzleTag(
  puzzleId: PuzzleId,
  data: { name: string; color: string }
) {
  const tagsApiUrl = `${API_PREFIX}/puzzles/${puzzleId}/tags`;
  return fetch(tagsApiUrl, {
    method: "POST",
    headers: {
      "X-CSRFToken": Cookies.get("csrftoken")!,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(data),
  }).then(handleErrors);
}

export default {
  getHunt,
  getPuzzles,
  getPuzzleChat,
  getAnnouncements,
  markAnnouncementsRead,
  sendPuzzleChat,
  getPuzzleChatMessage,
  retryPuzzleChat,
  getAnswerQueue,
  addPuzzle,
  deletePuzzle,
  updatePuzzle,
  addAnswer,
  deleteAnswer,
  editAnswer,
  editNotes,
  deletePuzzleTag,
  addPuzzleTag,
};
