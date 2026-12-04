import React from "react";
import { Modal } from "react-bootstrap";

import AddPuzzleModal from "./AddPuzzleModal";
import DeleteAnswerModal from "./DeleteAnswerModal";
import DeletePuzzleModal from "./DeletePuzzleModal";
import EditAnswerModal from "./EditAnswerModal";
import EditNotesModal from "./EditNotesModal";
import EditPuzzleModal from "./EditPuzzleModal";
import EditPuzzleTagsModal from "./EditPuzzleTagsModal";
import SubmitAnswerModal from "./SubmitAnswerModal";
import { useStore } from "./store";

const MODAL_COMPONENTS: Record<string, any> = {
  DELETE_PUZZLE: DeletePuzzleModal,
  EDIT_PUZZLE: EditPuzzleModal,
  ADD_PUZZLE: AddPuzzleModal,
  SUBMIT_ANSWER: SubmitAnswerModal,
  DELETE_ANSWER: DeleteAnswerModal,
  EDIT_ANSWER: EditAnswerModal,
  EDIT_NOTES: EditNotesModal,
  EDIT_TAGS: EditPuzzleTagsModal,
};

// Renders whichever modal the store's modalSlice says is open. Shared by the
// hunt dashboard and the puzzle page so both get the same dialogs.
export const ModalHost = () => {
  const modal = useStore((state) => state.modalSlice);
  const ModalComponent = MODAL_COMPONENTS[modal.type];
  return (
    <Modal
      animation={false}
      show={modal.show}
      onHide={modal.hideModal}
      scrollable={true}
    >
      {ModalComponent ? <ModalComponent {...modal.props} /> : null}
    </Modal>
  );
};
