"use client";

import {
  HubConnection,
  HubConnectionBuilder,
  HubConnectionState,
} from "@microsoft/signalr";
import { type CSSProperties, type FormEvent, useEffect, useRef, useState } from "react";
import LogoKarisik from "./LogoKarisik";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5079";
const MEMBERSHIP_STORAGE_KEY = "harfiyen.room-membership";

// ─── Tipler ───────────────────────────────────────────────────────────────────

type Player = {
  id: string;
  name: string;
  seat: number;
  isHost: boolean;
  isReady: boolean;
  isConnected: boolean;
  isAdmin: boolean;
};

type RoomSnapshot = {
  code: string;
  capacity: number;
  players: Player[];
};

type RoomMembership = {
  roomCode: string;
  playerId: string;
  playerToken: string;
  room: RoomSnapshot;
};

type QuestionDto = {
  index: number;
  definition: string;
  letters: string[]; // açık: harf, kapalı: ""
  openCount: number;
  totalLetters: number;
};

type ScoreDto = {
  playerId: string;
  playerName: string;
  score: number;
};

type QuestionResultDto = {
  fullAnswer: string;
  winnerPlayerName: string | null;
  earnedPoints: number;
  isCorrect: boolean;
};

type BoardSlotDto = {
  slotId: number;
  letter: string;
  letterCount: number;
  points: number;
  isResolved: boolean;
};

type GamePhase =
  | "Lobby"
  | "SelectingQuestion"
  | "TurnActive"
  | "ButtonRace"
  | "Answering"
  | "LetterReveal"
  | "QuestionResult"
  | "RoundEnd"
  | "GameOver";

type GameSnapshot = {
  roomCode: string;
  phase: GamePhase;
  round: number;
  questionIndex: number;
  question: QuestionDto | null;
  activePlayerId: string | null;
  secondsLeft: number;
  scores: ScoreDto[];
  board: BoardSlotDto[];
  lastResult: QuestionResultDto | null;
};

// ─── Parse yardımcıları ───────────────────────────────────────────────────────

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function parseRoomSnapshot(value: unknown): RoomSnapshot | null {
  if (
    !isRecord(value) ||
    typeof value.code !== "string" ||
    typeof value.capacity !== "number" ||
    !Array.isArray(value.players)
  ) {
    return null;
  }

  const players = value.players.filter(
    (player): player is Player =>
      isRecord(player) &&
      typeof player.id === "string" &&
      typeof player.name === "string" &&
      typeof player.seat === "number" &&
      typeof player.isHost === "boolean" &&
      typeof player.isReady === "boolean" &&
      typeof player.isConnected === "boolean" &&
      typeof player.isAdmin === "boolean",
  );

  if (players.length !== value.players.length) {
    return null;
  }

  return { code: value.code, capacity: value.capacity, players };
}

function parseRoomMembership(value: unknown): RoomMembership | null {
  if (
    !isRecord(value) ||
    typeof value.roomCode !== "string" ||
    typeof value.playerId !== "string" ||
    typeof value.playerToken !== "string"
  ) {
    return null;
  }

  const room = parseRoomSnapshot(value.room);
  return room
    ? {
        roomCode: value.roomCode,
        playerId: value.playerId,
        playerToken: value.playerToken,
        room,
      }
    : null;
}

const PHASE_MAP: Record<number, GamePhase> = {
  0: "Lobby",
  1: "SelectingQuestion",
  2: "TurnActive",
  3: "ButtonRace",
  4: "Answering",
  5: "LetterReveal",
  6: "QuestionResult",
  7: "RoundEnd",
  8: "GameOver",
};

function parseGameSnapshot(value: unknown): GameSnapshot | null {
  if (
    !isRecord(value) ||
    typeof value.roomCode !== "string" ||
    (typeof value.phase !== "string" && typeof value.phase !== "number") ||
    typeof value.round !== "number" ||
    typeof value.questionIndex !== "number" ||
    typeof value.secondsLeft !== "number" ||
    !Array.isArray(value.scores)
  ) {
    return null;
  }

  const phase: GamePhase | null =
    typeof value.phase === "string"
      ? (value.phase as GamePhase)
      : typeof value.phase === "number" && value.phase in PHASE_MAP
        ? PHASE_MAP[value.phase]
        : null;

  if (!phase) {
    return null;
  }

  let question: QuestionDto | null = null;
  if (isRecord(value.question)) {
    const q = value.question;
    if (
      typeof q.index === "number" &&
      typeof q.definition === "string" &&
      Array.isArray(q.letters) &&
      typeof q.openCount === "number" &&
      typeof q.totalLetters === "number"
    ) {
      question = {
        index: q.index,
        definition: q.definition,
        letters: q.letters as string[],
        openCount: q.openCount,
        totalLetters: q.totalLetters,
      };
    }
  }

  const scores: ScoreDto[] = value.scores
    .filter(
      (s): s is ScoreDto =>
        isRecord(s) &&
        typeof s.playerId === "string" &&
        typeof s.playerName === "string" &&
        typeof s.score === "number",
    )
    .sort((a, b) => b.score - a.score);

  let lastResult: QuestionResultDto | null = null;
  if (isRecord(value.lastResult)) {
    const lr = value.lastResult;
    if (
      typeof lr.fullAnswer === "string" &&
      typeof lr.earnedPoints === "number" &&
      typeof lr.isCorrect === "boolean"
    ) {
      lastResult = {
        fullAnswer: lr.fullAnswer,
        winnerPlayerName:
          typeof lr.winnerPlayerName === "string" ? lr.winnerPlayerName : null,
        earnedPoints: lr.earnedPoints,
        isCorrect: lr.isCorrect,
      };
    }
  }

  const board: BoardSlotDto[] = Array.isArray(value.board)
    ? value.board
        .filter(
          (b): b is BoardSlotDto =>
            isRecord(b) &&
            typeof b.slotId === "number" &&
            typeof b.letter === "string" &&
            typeof b.letterCount === "number" &&
            typeof b.points === "number" &&
            typeof b.isResolved === "boolean",
        )
        .sort((a, b) => a.slotId - b.slotId)
    : [];

  return {
    roomCode: value.roomCode as string,
    phase: phase,
    round: value.round as number,
    questionIndex: value.questionIndex as number,
    question,
    activePlayerId:
      typeof value.activePlayerId === "string" ? value.activePlayerId : null,
    secondsLeft: value.secondsLeft as number,
    scores,
    board,
    lastResult,
  };
}

// ─── HTTP yardımcısı ──────────────────────────────────────────────────────────

async function requestJson(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  const contentType = response.headers.get("content-type");

  if (!contentType?.includes("application/json")) {
    throw new Error("Sunucudan beklenen biçimde yanıt alınamadı.");
  }

  const payload: unknown = await response.json();
  if (!response.ok) {
    const detail =
      isRecord(payload) && typeof payload.detail === "string"
        ? payload.detail
        : "İstek tamamlanamadı.";
    throw new Error(detail);
  }

  return payload;
}

// ─── Ana bileşen ──────────────────────────────────────────────────────────────

/** Harf kutuları satıra sığmayan cevaplarda, hangi boşluklarda alt satıra geçileceğini bulur (kelimeler bölünmez). */
function findLineBreaks(letters: string[], maxPerLine: number): Set<number> {
  const breaks = new Set<number>();
  let lineStart = 0;
  let lastSpace = -1;
  letters.forEach((letter, i) => {
    if (letter === " ") lastSpace = i;
    else if (i - lineStart >= maxPerLine && lastSpace >= lineStart) {
      breaks.add(lastSpace);
      lineStart = lastSpace + 1;
    }
  });
  return breaks;
}

export default function Home() {
  const [playerName, setPlayerName] = useState("");
  const [roomCode, setRoomCode] = useState("");
  const [membership, setMembership] = useState<RoomMembership | null>(null);
  const [room, setRoom] = useState<RoomSnapshot | null>(null);
  const [game, setGame] = useState<GameSnapshot | null>(null);
  const [connectionState, setConnectionState] = useState("Bağlanıyor");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [notice, setNotice] = useState("");

  // Hata ve bilgi bildirimleri sağ altta açılır, kısa süre sonra kendiliğinden kapanır
  useEffect(() => {
    if (!errorMessage) return;
    const t = setTimeout(() => setErrorMessage(""), 6000);
    return () => clearTimeout(t);
  }, [errorMessage]);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(""), 4000);
    return () => clearTimeout(t);
  }, [notice]);
  const [answerInput, setAnswerInput] = useState("");

  // Doğru cevapta harfler, bilen oyuncunun kartına uçar
  const ucusAnahtari =
    game?.phase === "QuestionResult" && game.lastResult?.isCorrect && game.lastResult.winnerPlayerName
      ? `${game.round}-${game.questionIndex}-${game.lastResult.winnerPlayerName}`
      : null;
  const kazananAdi = game?.lastResult?.winnerPlayerName ?? null;
  const kazanilanPuan = game?.lastResult?.earnedPoints ?? 0;
  useEffect(() => {
    if (!ucusAnahtari || !kazananAdi) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const ucanlar: HTMLElement[] = [];
    const gizlenenler: HTMLElement[] = [];
    const zamanlayici = window.setTimeout(() => {
      const hedef = Array.from(document.querySelectorAll<HTMLElement>(".score-entry")).find(
        (el) => el.dataset.oyuncu === kazananAdi,
      );
      const kutular = Array.from(
        document.querySelectorAll<HTMLElement>(".question-card .letter-box:not(.is-space)"),
      );
      if (!hedef || kutular.length === 0) return;
      const avatar = hedef.querySelector<HTMLElement>(".score-avatar") ?? hedef;
      const h = avatar.getBoundingClientRect();
      const hx = h.left + h.width / 2;
      const hy = h.top + h.height / 2;
      let bitti = 0;
      kutular.forEach((kutu, i) => {
        const r = kutu.getBoundingClientRect();
        const kopya = kutu.cloneNode(true) as HTMLElement;
        kopya.classList.add("ucan-harf");
        Object.assign(kopya.style, {
          left: `${r.left}px`,
          top: `${r.top}px`,
          width: `${r.width}px`,
          height: `${r.height}px`,
          fontSize: getComputedStyle(kutu).fontSize,
          borderRadius: getComputedStyle(kutu).borderRadius,
        });
        document.body.appendChild(kopya);
        ucanlar.push(kopya);
        kutu.style.visibility = "hidden";
        gizlenenler.push(kutu);
        const dx = hx - (r.left + r.width / 2);
        const dy = hy - (r.top + r.height / 2);
        const yay = Math.min(-60, dy * 0.35) - 40;
        const anim = kopya.animate(
          [
            { transform: "translate(0,0) scale(1) rotate(0deg)", opacity: 1 },
            {
              transform: `translate(${dx * 0.5}px, ${dy * 0.5 + yay}px) scale(0.9) rotate(${i % 2 ? 8 : -8}deg)`,
              opacity: 1,
              offset: 0.55,
            },
            { transform: `translate(${dx}px, ${dy}px) scale(0.35) rotate(0deg)`, opacity: 0.2 },
          ],
          { duration: 700, delay: i * 55, easing: "cubic-bezier(.45,0,.3,1)", fill: "forwards" },
        );
        anim.onfinish = () => {
          kopya.remove();
          bitti += 1;
          if (bitti === 1) hedef.classList.add("is-kazandi");
          if (bitti === kutular.length) {
            const rozet = document.createElement("span");
            rozet.className = "puan-rozet";
            rozet.textContent = `+${kazanilanPuan}`;
            hedef.appendChild(rozet);
            ucanlar.push(rozet);
            window.setTimeout(() => {
              hedef.classList.remove("is-kazandi");
              rozet.remove();
            }, 1400);
          }
        };
      });
    }, 900);
    return () => {
      window.clearTimeout(zamanlayici);
      ucanlar.forEach((el) => el.remove());
      gizlenenler.forEach((el) => (el.style.visibility = ""));
      document.querySelectorAll(".score-entry.is-kazandi").forEach((el) => el.classList.remove("is-kazandi"));
    };
  }, [ucusAnahtari, kazananAdi, kazanilanPuan]);
  const hubRef = useRef<HubConnection | null>(null);

  // ─── Oturum geri yükleme ───────────────────────────────────────────────────

  useEffect(() => {
    const savedMembership = sessionStorage.getItem(MEMBERSHIP_STORAGE_KEY);
    if (!savedMembership) {
      return;
    }

    try {
      const restored = parseRoomMembership(JSON.parse(savedMembership));
      if (!restored) {
        throw new Error("Kaydedilen oda bilgileri geçersiz.");
      }
      setMembership(restored);
    } catch (error) {
      console.warn("Oda oturumu temizlendi:", error);
      sessionStorage.removeItem(MEMBERSHIP_STORAGE_KEY);
      setErrorMessage(
        "Önceki oda oturumu okunamadı. Yeni bir oda açabilir veya katılabilirsin.",
      );
    }
  }, []);

  // ─── SignalR bağlantısı ────────────────────────────────────────────────────

  useEffect(() => {
    if (!membership) {
      return;
    }

    let active = true;
    let connection: HubConnection | null = null;

    const connectToRoom = async () => {
      try {
        const snapshot = parseRoomSnapshot(
          await requestJson(
            `/api/rooms/${encodeURIComponent(membership.roomCode)}`,
          ),
        );
        if (!snapshot) {
          throw new Error("Oda bilgisi sunucudan beklenen biçimde alınamadı.");
        }
        if (active) {
          setRoom(snapshot);
        }

        const hubUrl = new URL(`${API_URL}/hubs/game`);
        hubUrl.searchParams.set("roomCode", membership.roomCode);
        hubUrl.searchParams.set("playerId", membership.playerId);
        hubUrl.searchParams.set("playerToken", membership.playerToken);

        connection = new HubConnectionBuilder()
          .withUrl(hubUrl.toString())
          .withAutomaticReconnect()
          .build();
        hubRef.current = connection;

        connection.on("RoomUpdated", (payload: unknown) => {
          const updatedRoom = parseRoomSnapshot(payload);
          if (updatedRoom) {
            setRoom(updatedRoom);
          }
        });

        connection.on("GameUpdated", (payload: unknown) => {
          const updatedGame = parseGameSnapshot(payload);
          if (updatedGame) {
            setGame((prevGame) => {
              if (
                !prevGame ||
                prevGame.questionIndex !== updatedGame.questionIndex ||
                prevGame.phase !== updatedGame.phase
              ) {
                setAnswerInput("");
              }
              return updatedGame;
            });
          }
        });

        connection.onreconnecting(() => {
          if (active) setConnectionState("Yeniden bağlanıyor");
        });
        connection.onreconnected(() => {
          if (active) {
            setConnectionState("Bağlı");
            setErrorMessage("");
          }
        });
        connection.onclose((error) => {
          if (active) {
            setConnectionState("Bağlantı kesildi");
            if (error) {
              setErrorMessage(`Oda bağlantısı kesildi: ${error.message}`);
            }
          }
        });

        await connection.start();
        if (active) {
          setConnectionState("Bağlı");
          setErrorMessage("");
        }
      } catch (error) {
        if (active) {
          setConnectionState("Bağlantı kurulamadı");
          setErrorMessage(
            error instanceof Error
              ? error.message
              : "Odaya bağlanırken bir hata oluştu.",
          );
        }
      }
    };

    void connectToRoom();

    return () => {
      active = false;
      hubRef.current = null;
      if (connection) {
        void connection.stop();
      }
    };
  }, [membership]);

  // ─── Event handler'lar ─────────────────────────────────────────────────────

  const saveMembership = (nextMembership: RoomMembership) => {
    sessionStorage.setItem(
      MEMBERSHIP_STORAGE_KEY,
      JSON.stringify(nextMembership),
    );
    setMembership(nextMembership);
    setRoom(nextMembership.room);
    setErrorMessage("");
    setNotice("");
  };

  const handleCreateRoom = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setIsSubmitting(true);
    setErrorMessage("");

    try {
      const createdRoom = parseRoomMembership(
        await requestJson("/api/rooms", {
          method: "POST",
          body: JSON.stringify({ playerName }),
        }),
      );
      if (!createdRoom) {
        throw new Error("Oda yanıtı beklenen biçimde alınamadı.");
      }
      saveMembership(createdRoom);
    } catch (error) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : "Oda oluşturulurken bir hata oluştu.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleJoinRoom = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setIsSubmitting(true);
    setErrorMessage("");

    const nameToUse = playerName.trim();
    if (!nameToUse) {
      setErrorMessage("Odaya katılmak için önce oyuncu adını gir.");
      document.getElementById("create-player-name")?.focus();
      setIsSubmitting(false);
      return;
    }

    try {
      const joinedRoom = parseRoomMembership(
        await requestJson(
          `/api/rooms/${encodeURIComponent(roomCode.trim())}/players`,
          {
            method: "POST",
            body: JSON.stringify({ playerName: nameToUse }),
          },
        ),
      );
      if (!joinedRoom) {
        throw new Error("Odaya katılma yanıtı beklenen biçimde alınamadı.");
      }
      saveMembership(joinedRoom);
    } catch (error) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : "Odaya katılırken bir hata oluştu.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleReady = async () => {
    const currentPlayer = room?.players.find(
      (player) => player.id === membership?.playerId,
    );
    const connection = hubRef.current;
    if (
      !currentPlayer ||
      !connection ||
      connection.state !== HubConnectionState.Connected
    ) {
      setErrorMessage("Hazır durumunu değiştirmek için oda bağlantısı kurulmalı.");
      return;
    }

    setErrorMessage("");
    try {
      await connection.invoke("SetReady", !currentPlayer.isReady);
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Hazır durumu güncellenemedi.",
      );
    }
  };

  const handleAddBots = async () => {
    const connection = hubRef.current;
    if (!connection || connection.state !== HubConnectionState.Connected) {
      setErrorMessage("Bot eklemek için oda bağlantısı gerekli.");
      return;
    }
    setErrorMessage("");
    try {
      await connection.invoke("AddTestBots");
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Botlar eklenemedi.",
      );
    }
  };

  const handleStartGame = async () => {
    const connection = hubRef.current;
    if (!connection || connection.state !== HubConnectionState.Connected) {
      setErrorMessage("Oyun başlatmak için bağlantı gerekli.");
      return;
    }
    setErrorMessage("");
    setIsSubmitting(true);
    try {
      await connection.invoke("StartGame");
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Oyun başlatılamadı.",
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSelectQuestion = async (slotId: number) => {
    const connection = hubRef.current;
    if (!connection || connection.state !== HubConnectionState.Connected) return;
    setErrorMessage("");
    try {
      await connection.invoke("SelectQuestion", slotId);
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Soru seçilemedi.",
      );
    }
  };

  const handlePressButton = async () => {
    const connection = hubRef.current;
    if (!connection || connection.state !== HubConnectionState.Connected) return;
    setErrorMessage("");
    try {
      await connection.invoke("PressButton");
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Butona basılamadı.",
      );
    }
  };

  const handleSubmitAnswer = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const connection = hubRef.current;
    if (
      !connection ||
      connection.state !== HubConnectionState.Connected ||
      !answerInput.trim()
    )
      return;

    setErrorMessage("");
    try {
      await connection.invoke("SubmitAnswer", answerInput.trim());
      setAnswerInput("");
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Cevap gönderilemedi.",
      );
    }
  };

  const handleStartNextRound = async () => {
    const connection = hubRef.current;
    if (!connection || connection.state !== HubConnectionState.Connected) return;
    setErrorMessage("");
    try {
      await connection.invoke("StartNextRound");
    } catch (error) {
      setErrorMessage(
        error instanceof Error ? error.message : "Sonraki tur başlatılamadı.",
      );
    }
  };

  const handleCopyCode = async () => {
    if (!room) return;
    try {
      await navigator.clipboard.writeText(room.code);
      setNotice("Oda kodu kopyalandı.");
    } catch (error) {
      setErrorMessage(
        error instanceof Error
          ? `Oda kodu kopyalanamadı: ${error.message}`
          : "Oda kodu kopyalanamadı.",
      );
    }
  };

  const handleLeaveRoom = async () => {
    await hubRef.current?.stop();
    hubRef.current = null;
    sessionStorage.removeItem(MEMBERSHIP_STORAGE_KEY);
    setMembership(null);
    setRoom(null);
    setGame(null);
    setConnectionState("Bağlanıyor");
    setErrorMessage("");
    setNotice("");
  };

  // ─── Hesaplanan değerler ───────────────────────────────────────────────────

  const currentPlayer = room?.players.find(
    (player) => player.id === membership?.playerId,
  );
  const isHost = currentPlayer?.isHost ?? false;
  const isAdmin = currentPlayer?.isAdmin ?? false;
  const everyoneReady = Boolean(
    room &&
      room.players.length === room.capacity &&
      room.players.every((player) => player.isReady),
  );

  const isMyTurn = game?.activePlayerId === membership?.playerId;
  const letters = game?.question?.letters ?? [];
  const isLongAnswer = letters.length > 16;
  const wideBreaks = isLongAnswer ? findLineBreaks(letters, 20) : new Set<number>();
  const narrowBreaks = isLongAnswer ? findLineBreaks(letters, 11) : new Set<number>();
  const selectedQuestionPoints =
    game?.phase === "QuestionResult"
      ? game.lastResult?.earnedPoints ?? 0
      : game?.question
        ? Math.max(
            0,
            (game.board.find((slot) => slot.slotId === game.questionIndex)?.points ?? 0) -
              Math.max(0, game.question.openCount - 1) * 10,
          )
        : 0;
  const canPressButton =
    game !== null &&
    (game.phase === "ButtonRace" || game.phase === "LetterReveal") &&
    (isAdmin || game.activePlayerId !== membership?.playerId);
  const canAnswer =
    game !== null &&
    (game.phase === "TurnActive" || game.phase === "Answering") &&
    (isAdmin || isMyTurn);

  // ─── Render ───────────────────────────────────────────────────────────────

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Harfiyen ana sayfa">
          <span className="brand-mark" aria-hidden="true">H</span>
          <span>harfiyen</span>
        </a>
      </header>

      {/* ─── OYUN EKRANI ──────────────────────────────────────────────────── */}
      {game && game.phase !== "Lobby" ? (
        <section className="game-screen">
          {/* Üst bar: tur / soru / bağlantı */}
          <div className="game-topbar">
            <span className="game-meta">
              Tur {game.round}/2 · Soru {game.questionIndex + 1}/24
            </span>
            <span
              className={`connection-pill ${connectionState === "Bağlı" ? "is-connected" : ""}`}
            >
              <span />
              {connectionState}
            </span>
          </div>

          {/* Puan tablosu */}
          <div className="score-bar">
            {game.scores.map((s) => (
              <div
                key={s.playerId}
                className={`score-entry ${s.playerId === membership?.playerId ? "is-me" : ""} ${s.playerId === game.activePlayerId ? "is-active" : ""}`}
                aria-current={s.playerId === game.activePlayerId ? "true" : undefined}
                data-oyuncu={s.playerName}
              >
                <span className="score-avatar" aria-hidden="true">
                  {s.playerName.replace(/^Bot\s+/i, "").slice(0, 1).toLocaleUpperCase("tr-TR")}
                </span>
                <span className="score-name">{s.playerName}</span>
                <span className="score-value">{s.score}</span>
              </div>
            ))}
          </div>

          {/* Soru & harfler */}
          {game.phase === "RoundEnd" ? (
            <div className="round-end-card">
              <p className="eyebrow">
                <span className="eyebrow-dot" /> {game.round}. tur tamamlandı
              </p>
              <h2>Ara sonuçlar</h2>
              <ol className="final-scores">
                {game.scores.map((s, i) => (
                  <li key={s.playerId}>
                    <span className="rank">#{i + 1}</span>
                    <span>{s.playerName}</span>
                    <span className="pts">{s.score} puan</span>
                  </li>
                ))}
              </ol>
              {isHost && (
                <button
                  className="primary-button"
                  type="button"
                  onClick={handleStartNextRound}
                >
                  2. Turu Başlat <span aria-hidden="true">→</span>
                </button>
              )}
              {!isHost && (
                <p className="room-hint">Oda sahibi 2. turu başlatacak…</p>
              )}
            </div>
          ) : game.phase === "GameOver" ? (
            <div className="round-end-card">
              <p className="eyebrow">
                <span className="eyebrow-dot" /> Oyun bitti!
              </p>
              <h2>Sonuçlar</h2>
              <ol className="final-scores">
                {game.scores.map((s, i) => (
                  <li key={s.playerId}>
                    <span className="rank">#{i + 1}</span>
                    <span>{s.playerName}</span>
                    <span className="pts">{s.score} puan</span>
                  </li>
                ))}
              </ol>
              <button
                className="primary-button"
                type="button"
                onClick={handleLeaveRoom}
              >
                Ana sayfaya dön <span aria-hidden="true">→</span>
              </button>
            </div>
          ) : game.phase === "SelectingQuestion" ? (
            <div className="board-card">
              <div className="board-grid">
                {game.board.map((slot) => {
                  const canSelect = (isAdmin || isMyTurn) && !slot.isResolved;
                  return (
                    <button
                      key={slot.slotId}
                      className={`board-slot ${slot.isResolved ? "is-resolved" : ""} ${canSelect ? "can-select" : ""}`}
                      type="button"
                      disabled={!canSelect}
                      aria-label={`${slot.letter} harfi, ${slot.points} puan${slot.isResolved ? ", çözüldü" : ""}`}
                      onClick={() => handleSelectQuestion(slot.slotId)}
                    >
                      <span className="slot-letter">{slot.letter}</span>
                      <span className="slot-points">{slot.points} P</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div
              className={`question-card ${game.phase === "QuestionResult" && game.lastResult?.isCorrect ? "is-correct" : ""}`}
              data-soru={game.questionIndex + 1}
            >
              {/* Tanım */}
              <div className="question-definition">
                <p
                  className={`definition-text ${(game.question?.definition.length ?? 0) > 90 ? "is-long" : (game.question?.definition.length ?? 0) > 55 ? "is-medium" : ""}`}
                >
                  {game.question?.definition ?? "Yükleniyor…"}
                </p>
              </div>

              {/* Harfler */}
              <div className="question-content-row">
                <div
                  className={`letter-row ${isLongAnswer ? "is-long" : letters.length > 10 ? "is-many" : ""}`}
                  aria-label="Cevap harfleri"
                >
                  {letters.map((letter, i) => {
                    const isSpace = letter === " ";
                    return (
                      <span
                        key={i}
                        className={`letter-box ${isSpace ? "is-space" : letter ? "is-open" : ""} ${wideBreaks.has(i) ? "is-break-wide" : ""} ${narrowBreaks.has(i) ? "is-break-narrow" : ""}`}
                      >
                        {isSpace ? "" : letter || "_"}
                      </span>
                    );
                  })}
                </div>
                <div className="question-side-info">
                  <div
                    className={`metric-box timer-box ${game.secondsLeft <= 10 ? "is-low" : ""}`}
                    style={{ "--kalan": Math.min(1, game.secondsLeft / 60) } as CSSProperties}
                    role="timer"
                    aria-label={`Kelime için kalan süre: ${game.secondsLeft} saniye`}
                  >
                    {game.secondsLeft}
                  </div>
                  <div
                    className="metric-box points-box"
                    aria-label={`${selectedQuestionPoints} puan`}
                  >
                    {selectedQuestionPoints}
                    <small>puan</small>
                  </div>
                </div>
              </div>

              {/* Buton: cevap formu veya butona bas (yeri hep ayrılı, kart boyu sabit) */}
              <div className="answer-area">
              {canAnswer ? (
                <form
                  className="answer-form"
                  onSubmit={handleSubmitAnswer}
                >
                  <input
                    autoComplete="off"
                    autoFocus
                    autoCapitalize="characters"
                    className="answer-input"
                    lang="tr"
                    onChange={(e) =>
                      setAnswerInput(e.target.value.toLocaleUpperCase("tr-TR"))
                    }
                    placeholder="Cevabını yaz…"
                    value={answerInput}
                  />
                  <button
                    className="primary-button answer-submit"
                    type="submit"
                    disabled={!answerInput.trim()}
                  >
                    Cevapla <span aria-hidden="true">→</span>
                  </button>
                </form>
              ) : canPressButton ? (
                <button
                  className="buzz-button"
                  type="button"
                  onClick={handlePressButton}
                >
                  Butona bas
                </button>
              ) : null}
              </div>
            </div>
          )}

          {errorMessage && (
            <p className="feedback error-feedback" role="alert">
              {errorMessage}
            </p>
          )}
        </section>
      ) : (
        /* ─── LOBİ / ODA GİRİŞİ ─────────────────────────────────────────────── */
        <section className={`hero ${membership && room ? "is-waiting" : "is-start"}`}>
          <section className="room-panel" aria-labelledby="room-panel-title">
            {membership && room ? (
              <>
                <div className="panel-heading">
                  <div>
                    <h2 id="room-panel-title">Oda</h2>
                  </div>
                  <span
                    className={`connection-pill ${connectionState === "Bağlı" ? "is-connected" : ""}`}
                  >
                    <span />
                    {connectionState}
                  </span>
                </div>

                <div className="room-code-card">
                  <div>
                    <span className="field-label">Oda kodu</span>
                    <strong className="room-code">{room.code}</strong>
                  </div>
                  <button
                    className="copy-button"
                    type="button"
                    onClick={handleCopyCode}
                  >
                    Kodu kopyala
                  </button>
                </div>

                <div className="roster-heading">
                  <span>Oyuncular</span>
                  <span>
                    {room.players.length}/{room.capacity}
                  </span>
                </div>
                <ol className="player-list">
                  {Array.from({ length: room.capacity }, (_, index) => {
                    const player = room.players.find(
                      (candidate) => candidate.seat === index + 1,
                    );
                    return (
                      <li className="player-slot" key={index}>
                        <span
                          className={`player-avatar ${player?.isHost ? "is-host" : ""}`}
                        >
                          {player
                            ? player.name.slice(0, 1).toLocaleUpperCase("tr-TR")
                            : "—"}
                        </span>
                        <span className="player-name">
                          {player?.name ?? "Oyuncu bekleniyor"}
                          {player?.isHost && <small>Oda sahibi</small>}
                        </span>
                        {player && (
                          <span
                            className={`player-status ${player.isReady ? "is-ready" : ""}`}
                          >
                            {player.isReady
                              ? "Hazır"
                              : player.isConnected
                                ? "Bekliyor"
                                : "Çevrim dışı"}
                          </span>
                        )}
                      </li>
                    );
                  })}
                </ol>

                <button
                  className={`primary-button ready-button ${currentPlayer?.isReady ? "is-ready" : ""}`}
                  type="button"
                  aria-pressed={currentPlayer?.isReady ?? false}
                  onClick={handleReady}
                  disabled={connectionState !== "Bağlı"}
                >
                  {currentPlayer?.isReady ? "Hazır durumunu geri al" : "Hazırım"}
                </button>

                {isHost && room.players.length < room.capacity && (
                  <button
                    className="secondary-button"
                    type="button"
                    onClick={handleAddBots}
                    disabled={connectionState !== "Bağlı"}
                    style={{
                      marginTop: "8px",
                      width: "100%",
                      justifyContent: "center",
                      display: "flex",
                      alignItems: "center",
                      gap: "6px",
                      fontSize: "12px",
                    }}
                  >
                    Test için bot ekle ({room.capacity - room.players.length} oyuncu)
                  </button>
                )}

                {isHost && everyoneReady && (
                  <button
                    className="primary-button start-button"
                    type="button"
                    onClick={handleStartGame}
                    disabled={connectionState !== "Bağlı" || isSubmitting}
                  >
                    {isSubmitting ? "Oyun başlatılıyor..." : "Oyunu başlat"} <span aria-hidden="true">→</span>
                  </button>
                )}

                <p className="room-hint" aria-live="polite">
                  {everyoneReady
                    ? isHost
                      ? "Herkes hazır! Oyunu başlatabilirsin."
                      : "Herkes hazır! Oda sahibi oyunu başlatacak."
                    : "Dört oyuncu katılıp hazır olduğunda oda başlayabilecek."}
                </p>
                <button
                  className="text-button leave-button"
                  type="button"
                  onClick={handleLeaveRoom}
                >
                  Odadan ayrıl
                </button>
              </>
            ) : (
              <>
                <div className="panel-heading">
                  <div>
                    <h2 id="room-panel-title">
                      Dört kişi, tek kelime, <em>büyük kapışma!</em>
                    </h2>
                    <p className="panel-lead">
                      Tanımı oku, butona ilk sen bas, harfler açılmadan kelimeyi kap. Oda kur ya da kodla katıl.
                    </p>
                  </div>
                  <LogoKarisik />
                </div>

                <form className="room-form" onSubmit={handleCreateRoom}>
                  <label htmlFor="create-player-name">Oyuncu adın</label>
                  <input
                    autoComplete="nickname"
                    id="create-player-name"
                    maxLength={20}
                    onChange={(event) => setPlayerName(event.target.value)}
                    placeholder="Adını yaz"
                    required
                    value={playerName}
                  />
                  <button
                    className="primary-button"
                    type="submit"
                    disabled={isSubmitting}
                  >
                    {isSubmitting ? "Oda açılıyor..." : "Yeni oda oluştur"}
                    <span aria-hidden="true">→</span>
                  </button>
                </form>

                <div className="form-divider">
                  <span>Ya da</span>
                </div>

                <form className="join-form" onSubmit={handleJoinRoom}>
                  <label htmlFor="join-room-code">Oda kodun varsa katıl</label>
                  <div className="join-controls">
                    <input
                      autoCapitalize="characters"
                      id="join-room-code"
                      maxLength={6}
                      onChange={(event) =>
                        setRoomCode(event.target.value.toLocaleUpperCase("tr-TR"))
                      }
                      placeholder="Örn. 4K8M2P"
                      required
                      value={roomCode}
                    />
                    <button
                      className="secondary-button"
                      type="submit"
                      disabled={isSubmitting}
                    >
                      Katıl
                    </button>
                  </div>
                </form>
              </>
            )}

            {errorMessage && (
              <p className="feedback error-feedback" role="alert">
                {errorMessage}
              </p>
            )}
            {notice && (
              <p className="feedback success-feedback" role="status">
                {notice}
              </p>
            )}
          </section>
          {!(membership && room) && (
            <ol className="how-steps">
              <li><strong>Tanımı oku</strong><span>Ekranda bir tanım belirir, cevap harf kutularında saklıdır.</span></li>
              <li><strong>Butona bas</strong><span>İlk basan cevaplama hakkını kazanır. Harfler açıldıkça puan düşer.</span></li>
              <li><strong>Puanı topla</strong><span>Doğru cevap harf sayısı × 10 puan getirir.</span></li>
            </ol>
          )}
        </section>
      )}

      <footer className="footer" style={{ justifyContent: "center" }}>
        <span>harfiyen</span>
      </footer>
    </main>
  );
}
