import React from "react";
import { Button, Spinner } from "react-bootstrap";
import { useTranslation } from "react-i18next";

// After the sheet loads, Google Sheets grabs keyboard focus. For this long
// afterwards, if focus jumps into the iframe without the pointer being over
// it, we hand focus back to whatever had it (e.g. the chat composer).
const FOCUS_GUARD_MS = 3000;

function SheetFrame({
  embedUrl,
  title,
  coverForDrag,
}: {
  embedUrl: string;
  title: string;
  coverForDrag: boolean;
}) {
  const { t } = useTranslation();
  const iframeRef = React.useRef<HTMLIFrameElement>(null);
  const [loaded, setLoaded] = React.useState(false);
  const pointerOverSheet = React.useRef(false);
  const guardUntil = React.useRef(0);
  const lastOutsideFocus = React.useRef<HTMLElement | null>(null);

  // Remember the last element outside the sheet that had focus.
  React.useEffect(() => {
    const onFocusIn = (e: FocusEvent) => {
      if (e.target instanceof HTMLElement && e.target !== iframeRef.current) {
        lastOutsideFocus.current = e.target;
      }
    };
    document.addEventListener("focusin", onFocusIn);
    return () => document.removeEventListener("focusin", onFocusIn);
  }, []);

  // Focus moving into a cross-origin iframe shows up as a window blur.
  React.useEffect(() => {
    const onBlur = () => {
      window.setTimeout(() => {
        const stolen =
          document.activeElement === iframeRef.current &&
          Date.now() < guardUntil.current &&
          !pointerOverSheet.current;
        const previous = lastOutsideFocus.current;
        if (stolen && previous && document.contains(previous)) {
          previous.focus({ preventScroll: true });
        }
      }, 0);
    };
    window.addEventListener("blur", onBlur);
    return () => window.removeEventListener("blur", onBlur);
  }, []);

  React.useEffect(() => {
    setLoaded(false);
  }, [embedUrl]);

  return (
    <div className="cb-sheet-frame">
      <iframe
        ref={iframeRef}
        src={embedUrl}
        title={title}
        onLoad={() => {
          guardUntil.current = Date.now() + FOCUS_GUARD_MS;
          setLoaded(true);
        }}
        onMouseEnter={() => {
          pointerOverSheet.current = true;
        }}
        onMouseLeave={() => {
          pointerOverSheet.current = false;
        }}
      />
      {!loaded ? (
        <div className="cb-sheet-overlay" aria-live="polite">
          <Spinner animation="border" size="sm" className="me-2" />
          {t("puzzle-sheet-loading")}
        </div>
      ) : coverForDrag ? (
        // Transparent: keeps pointer events in this page while resizing.
        <div className="cb-sheet-overlay cb-sheet-overlay-clear" />
      ) : null}
    </div>
  );
}

function EmptyState({
  title,
  body,
  children,
}: {
  title: string;
  body: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="cb-sheet-empty">
      <div className="cb-sheet-empty-icon" aria-hidden="true">
        📄
      </div>
      <h2 className="h5">{title}</h2>
      <p className="text-body-secondary mb-3">{body}</p>
      {children}
    </div>
  );
}

export function SheetPane({
  puzzleName,
  sheetUrl,
  sheetEmbedUrl,
  hasSheetNow,
  coverForDrag,
}: {
  puzzleName: string;
  sheetUrl: string;
  sheetEmbedUrl: string | null;
  // Live from the API: the sheet may be created after this page was served.
  hasSheetNow: boolean;
  coverForDrag: boolean;
}) {
  const { t } = useTranslation();

  if (sheetEmbedUrl) {
    return (
      <SheetFrame
        embedUrl={sheetEmbedUrl}
        title={t("puzzle-sheet-title", { name: puzzleName })}
        coverForDrag={coverForDrag}
      />
    );
  }

  if (sheetUrl) {
    return (
      <EmptyState
        title={t("puzzle-sheet-not-embeddable-title")}
        body={t("puzzle-sheet-not-embeddable-body")}
      >
        <a
          className="btn btn-primary"
          href={sheetUrl}
          target="_blank"
          rel="noopener noreferrer"
        >
          {t("puzzle-open-sheet-new-tab")}
        </a>
      </EmptyState>
    );
  }

  if (hasSheetNow) {
    return (
      <EmptyState
        title={t("puzzle-sheet-ready-title")}
        body={t("puzzle-sheet-ready-body")}
      >
        <Button onClick={() => window.location.reload()}>
          {t("puzzle-sheet-ready-reload")}
        </Button>
      </EmptyState>
    );
  }

  return (
    <EmptyState
      title={t("puzzle-no-sheet-title")}
      body={t("puzzle-no-sheet-body")}
    />
  );
}
