"use client";

import {
  HubConnection,
  HubConnectionBuilder,
  HubConnectionState,
} from "@microsoft/signalr";
import { type CSSProperties, type FormEvent, useEffect, useRef, useState } from "react";
import Antrenman from "./Antrenman";
import { findLineBreaks } from "./harfler";
import GeriDugmesi from "./GeriDugmesi";
import HataBildir from "./HataBildir";
import Karakter, { HAYVANLAR, karakterOku, karakterYaz, type KarakterSecimi } from "./Karakter";
import KarakterSec from "./KarakterSec";
import ModSecimi, { Taslar } from "./ModSecimi";
import NasilOynanir from "./NasilOynanir";
import OdadanAyril, { OdaKapandi } from "./OdadanAyril";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5079";
const MEMBERSHIP_STORAGE_KEY = "harfiyen.room-membership";
const KARAKTER_STORAGE_KEY = "harfiyen.karakter";

// ─── Tipler ───────────────────────────────────────────────────────────────────

type Player = {
  id: string;
  name: string;
  seat: number;
  isHost: boolean;
  isReady: boolean;
  isConnected: boolean;
  isAdmin: boolean;
  character?: string | null; // karakterYaz biçiminde; yoksa baş harf gösterilir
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
  /** Sonuç ekranında: cevaptan hemen önceki harfler (kapalı: ""). Dönen kutunun ön yüzü buna göre çizilir. */
  oncekiHarfler?: string[];
};

/** Ekrana en son gelen soru; harf seçme ekranında da "Hata bildir" ile bildirilebilir. */
type SonSoru = { round: number; slotId: number; tanim: string };

/** Doğru cevaptan sonra kazananın kartındaki puan toplama animasyonunun durumu. */
type PuanAnimasyonu = {
  anahtar: string;
  asama: "rozet" | "toplaniyor" | "bitti";
  biriken: number; // harfler karta ulaştıkça 0'dan artan "+ puan"
  eklenen: number; // kazanılan puanın şu ana kadar toplama katılan kısmı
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

class IstekHatasi extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function requestJson(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  const contentType = response.headers.get("content-type");

  // Sunucu hataları "application/problem+json" olarak gelir
  if (!contentType || !/application\/(problem\+)?json/.test(contentType)) {
    throw new Error("Sunucudan beklenen biçimde yanıt alınamadı.");
  }

  const payload: unknown = await response.json();
  if (!response.ok) {
    const detail =
      isRecord(payload) && typeof payload.detail === "string"
        ? payload.detail
        : "İstek tamamlanamadı.";
    throw new IstekHatasi(detail, response.status);
  }

  return payload;
}

// ─── Ana bileşen ──────────────────────────────────────────────────────────────

export default function Home() {
  const [playerName, setPlayerName] = useState("");
  const [ekran, setEkran] = useState<"secim" | "oyun" | "antrenman">("secim");
  const [roomCode, setRoomCode] = useState("");
  const [karakter, setKarakter] = useState<KarakterSecimi>({ hayvan: 0, bas: 0, goz: 0, boyun: 0 });
  const [membership, setMembership] = useState<RoomMembership | null>(null);
  const [room, setRoom] = useState<RoomSnapshot | null>(null);
  const [game, setGame] = useState<GameSnapshot | null>(null);
  const [connectionState, setConnectionState] = useState("Bağlanıyor");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [notice, setNotice] = useState("");
  const [kapanmaNedeni, setKapanmaNedeni] = useState("");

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
  const [sonSoru, setSonSoru] = useState<SonSoru | null>(null);

  // Doğru cevapta harfler bilen oyuncunun kartındaki "+ puan"a uçup onu artırır, sonra o puan toplama katılır, kart eski boyuna döner.
  // Sunucu sonucu 4 sn gösterir; bütün sıra bu süreye sığmalı.
  const [puanAnimasyonu, setPuanAnimasyonu] = useState<PuanAnimasyonu | null>(null);
  const ucusAnahtari =
    game?.phase === "QuestionResult" && game.lastResult?.isCorrect && game.lastResult.winnerPlayerName
      ? `${game.round}-${game.questionIndex}-${game.lastResult.winnerPlayerName}`
      : null;
  const kazananAdi = game?.lastResult?.winnerPlayerName ?? null;
  const kazanilanPuan = game?.lastResult?.earnedPoints ?? 0;
  const kazananId = ucusAnahtari
    ? game?.scores.find((s) => s.playerName === kazananAdi)?.playerId ?? null
    : null;
  const puanAnimi = ucusAnahtari && puanAnimasyonu?.anahtar === ucusAnahtari ? puanAnimasyonu : null;
  // Sunucudan gelen puan kazanılanı zaten içerir; animasyon ekleyene kadar eski puan gösterilir
  const bekleyenPuan = kazanilanPuan - (puanAnimi?.eklenen ?? 0);
  useEffect(() => {
    if (!ucusAnahtari || !kazananId) return;
    const azHareket = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const zamanlayicilar: number[] = [];
    let kare = 0;
    const sonra = (ms: number, is: () => void) => {
      zamanlayicilar.push(window.setTimeout(is, ms));
    };
    const asamaGec = (asama: PuanAnimasyonu["asama"], eklenen: number, biriken = kazanilanPuan) =>
      setPuanAnimasyonu({ anahtar: ucusAnahtari, asama, biriken, eklenen });
    const puaniTopla = () => {
      asamaGec("rozet", 0);
      const bekle = azHareket ? 1000 : 450; // "240 + 60" okunabilsin
      sonra(bekle, () => asamaGec("toplaniyor", 0));
      sonra(bekle + 250, () => {
        if (azHareket) {
          asamaGec("toplaniyor", kazanilanPuan);
          return;
        }
        const baslangic = performance.now();
        const say = (simdi: number) => {
          const oran = Math.min(1, Math.max(0, simdi - baslangic) / 400);
          asamaGec("toplaniyor", Math.round(kazanilanPuan * oran));
          if (oran < 1) kare = requestAnimationFrame(say);
        };
        kare = requestAnimationFrame(say);
      });
      sonra(bekle + 850, () => {
        cancelAnimationFrame(kare);
        asamaGec("bitti", kazanilanPuan);
      });
    };
    const ucanlar: HTMLElement[] = [];
    const gizlenenler: HTMLElement[] = [];
    // "+ 0" harflerden önce açılır ki uçuş başlarken yeri belli olsun
    if (!azHareket) sonra(550, () => asamaGec("rozet", 0, 0));
    sonra(900, () => {
      const hedef = Array.from(document.querySelectorAll<HTMLElement>(".score-entry")).find(
        (el) => el.dataset.oyuncu === kazananId,
      );
      const kutular = Array.from(
        document.querySelectorAll<HTMLElement>(".question-card .letter-box:not(.is-space)"),
      );
      if (!hedef || kutular.length === 0 || azHareket) {
        puaniTopla();
        return;
      }
      // Uzun cevaplarda harfler daha sık uçar ki puan toplama süreye sığsın
      const aralik = Math.min(55, 400 / kutular.length);
      const varis =
        hedef.querySelector<HTMLElement>(".eklenen-sayi") ??
        hedef.querySelector<HTMLElement>(".score-value") ??
        hedef;
      const h = varis.getBoundingClientRect();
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
          { duration: 700, delay: i * aralik, easing: "cubic-bezier(.45,0,.3,1)", fill: "forwards" },
        );
        anim.onfinish = () => {
          kopya.remove();
          bitti += 1;
          if (bitti === kutular.length) puaniTopla();
          else asamaGec("rozet", 0, Math.round((kazanilanPuan * bitti) / kutular.length));
        };
      });
    });
    return () => {
      zamanlayicilar.forEach((z) => window.clearTimeout(z));
      cancelAnimationFrame(kare);
      ucanlar.forEach((el) => el.remove());
      gizlenenler.forEach((el) => (el.style.visibility = ""));
      setPuanAnimasyonu(null);
    };
  }, [ucusAnahtari, kazananId, kazanilanPuan]);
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

  const odadanCik = () => {
    sessionStorage.removeItem(MEMBERSHIP_STORAGE_KEY);
    setMembership(null); // bağlantıyı da kapatır
    setRoom(null);
    setGame(null);
    setEkran("secim");
    setSonSoru(null);
    setConnectionState("Bağlanıyor");
    setErrorMessage("");
    setNotice("");
  };

  // ─── SignalR bağlantısı ────────────────────────────────────────────────────

  useEffect(() => {
    if (!membership) {
      return;
    }

    let active = true;
    let connection: HubConnection | null = null;

    const odaKapandi = (neden: string) => {
      if (!active) return;
      odadanCik();
      setKapanmaNedeni(neden);
    };
    const odaArtikYok = (error: unknown) => error instanceof IstekHatasi && error.status === 404;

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

        connection.on("RoomClosed", (neden: unknown) => {
          odaKapandi(typeof neden === "string" ? neden : "Bu oda artık açık değil.");
        });

        connection.on("PlayerLeft", (ad: unknown) => {
          if (active && typeof ad === "string") setNotice(`${ad} odadan ayrıldı.`);
        });

        connection.on("GameUpdated", (payload: unknown) => {
          const updatedGame = parseGameSnapshot(payload);
          if (updatedGame) {
            const { question, round, questionIndex } = updatedGame;
            if (question) {
              setSonSoru((onceki) =>
                onceki?.round === round && onceki.slotId === questionIndex
                  ? onceki
                  : { round, slotId: questionIndex, tanim: question.definition },
              );
            }
            setGame((prevGame) => {
              if (
                !prevGame ||
                prevGame.questionIndex !== updatedGame.questionIndex ||
                prevGame.phase !== updatedGame.phase
              ) {
                setAnswerInput("");
              }
              if (updatedGame.phase === "QuestionResult" && prevGame) {
                return {
                  ...updatedGame,
                  oncekiHarfler:
                    prevGame.phase === "QuestionResult"
                      ? prevGame.oncekiHarfler
                      : prevGame.question?.letters,
                };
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
            // Oda biz bağlı değilken kapanmış olabilir
            requestJson(`/api/rooms/${encodeURIComponent(membership.roomCode)}`).catch((hata) => {
              if (odaArtikYok(hata)) odaKapandi("Bu oda artık açık değil.");
            });
          }
        });

        await connection.start();
        if (active) {
          setConnectionState("Bağlı");
          setErrorMessage("");
        }
      } catch (error) {
        if (odaArtikYok(error)) {
          odaKapandi("Bu oda artık açık değil.");
        } else if (active) {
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
          body: JSON.stringify({ playerName, character: karakterYaz(karakter) }),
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
            body: JSON.stringify({ playerName: nameToUse, character: karakterYaz(karakter) }),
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

  const handleReportQuestion = async (soru: SonSoru, sebep: string, aciklama: string) => {
    const connection = hubRef.current;
    if (!connection || connection.state !== HubConnectionState.Connected) {
      throw new Error("Bildirim için oda bağlantısı gerekli. Biraz sonra tekrar dene.");
    }
    try {
      await connection.invoke("ReportQuestion", soru.round, soru.slotId, sebep, aciklama);
    } catch (error) {
      // SignalR, sunucunun mesajının başına kendi İngilizce açıklamasını ekler
      const mesaj = error instanceof Error ? error.message.split("HubException: ")[1] : undefined;
      throw new Error(mesaj ?? "Bildirim gönderilemedi. Biraz sonra tekrar dene.");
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
    const connection = hubRef.current;
    if (connection?.state === HubConnectionState.Connected) {
      try {
        await connection.invoke("LeaveRoom");
      } catch (error) {
        // Sunucuya ulaşılamasa da oyuncu odada kilitli kalmasın
        console.warn("Odadan ayrılma sunucuya bildirilemedi:", error);
      }
    }
    odadanCik();
  };

  const moduSec = () => {
    setErrorMessage("");
    setEkran("secim");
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

  const oyunSuruyor = game !== null && game.phase !== "Lobby";
  const yalnizMi = (room?.players.length ?? 0) <= 1;
  const ayrilmaUyarisi = isHost
    ? yalnizMi
      ? null
      : "Oda sahibi sensin. Sen ayrılınca oda kapanır ve herkes odadan düşer."
    : oyunSuruyor
      ? "Oyun başladığı için bu odaya geri dönemezsin. Diğerleri oyuna sensiz devam eder."
      : null;
  const ayrilDugmesi = (
    <OdadanAyril
      uyari={ayrilmaUyarisi}
      onayYazisi={isHost ? "Ayrıl ve odayı kapat" : "Ayrıl"}
      onAyril={handleLeaveRoom}
    />
  );

  // Sonuç ekranı boyunca kartların yeri değişmesin: kazanan, eski puanının sırasında kalır
  const oncekiPuan = (s: ScoreDto) => s.score - (s.playerId === kazananId ? kazanilanPuan : 0);
  const koltuk = (s: ScoreDto) => room?.players.find((p) => p.id === s.playerId)?.seat ?? 0;
  const kartSirasi = kazananId
    ? [...(game?.scores ?? [])].sort((a, b) => oncekiPuan(b) - oncekiPuan(a) || koltuk(a) - koltuk(b))
    : game?.scores ?? [];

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
  // Biri cevap verirken sayaç onun süresini gösterir (sunucudaki sürelerle aynı olmalı)
  const isAnswerTime = game?.phase === "TurnActive" || game?.phase === "Answering";
  const timerTotal = isAnswerTime ? 10 : 60;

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

          <div className="oyun-araclari">
            {sonSoru && sonSoru.round === game.round && (
              <HataBildir soru={sonSoru} onGonder={handleReportQuestion} />
            )}
            {game.phase !== "GameOver" && ayrilDugmesi}
          </div>

          {/* Puan tablosu */}
          <div className="score-bar">
            {kartSirasi.map((s) => {
              const kazandi = s.playerId === kazananId;
              const oyuncu = room?.players.find((p) => p.id === s.playerId);
              const hayvan = karakterOku(oyuncu?.character);
              const asama = kazandi ? puanAnimi?.asama : undefined;
              // Cevap verenin kartı, cevap verirken ve puanı eklenirken büyük ve lacivert durur
              const puanAliyor = kazandi && asama !== "bitti";
              const sirada = s.playerId === game.activePlayerId;
              const cevapliyor =
                puanAliyor || (sirada && (game.phase === "TurnActive" || game.phase === "Answering"));
              return (
                <div
                  key={s.playerId}
                  className={`score-entry ${s.playerId === membership?.playerId ? "is-me" : ""} ${sirada || puanAliyor ? "is-active" : ""} ${cevapliyor ? "is-cevapliyor" : ""} ${puanAliyor ? "is-kazandi" : ""}`}
                  aria-current={sirada ? "true" : undefined}
                  data-oyuncu={s.playerId}
                >
                  <span className="score-avatar" aria-hidden="true">
                    {hayvan ? (
                      <Karakter secim={hayvan} />
                    ) : (
                      s.playerName.replace(/^Bot\s+/i, "").slice(0, 1).toLocaleUpperCase("tr-TR")
                    )}
                  </span>
                  <span className="score-name">
                    {oyuncu?.isHost && (
                      <svg className="sahip-taci" viewBox="0 0 21 17" role="img" aria-label="Oda sahibi">
                        <title>Oda sahibi</title>
                        <path d="M2 15V4l5 4 3.5-6L14 8l5-4v11z" />
                      </svg>
                    )}
                    {s.playerName}
                  </span>
                  <span className="score-value">
                    {kazandi ? s.score - bekleyenPuan : s.score}
                    {(asama === "rozet" || asama === "toplaniyor") && kazanilanPuan > 0 && (
                      <span className={`eklenen-puan ${asama === "toplaniyor" ? "is-toplaniyor" : ""}`}>
                        +{" "}
                        {/* Yer baştan ayrılır; rakam sayısı artınca yazı kaymaz */}
                        <span
                          className="eklenen-sayi"
                          style={{ minWidth: `${String(kazanilanPuan).length}ch` }}
                        >
                          {puanAnimi?.biriken ?? 0}
                        </span>
                      </span>
                    )}
                  </span>
                </div>
              );
            })}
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
                        className={`letter-box ${isSpace ? "is-space" : letter ? "is-open" : ""} ${game.oncekiHarfler?.[i] === "" ? "was-closed" : ""} ${wideBreaks.has(i) ? "is-break-wide" : ""} ${narrowBreaks.has(i) ? "is-break-narrow" : ""}`}
                      >
                        {isSpace ? "" : letter || "_"}
                      </span>
                    );
                  })}
                </div>
                <div className="question-side-info">
                  <div
                    className={`metric-box timer-box ${game.secondsLeft <= (isAnswerTime ? 5 : 10) ? "is-low" : ""}`}
                    style={{ "--kalan": Math.min(1, game.secondsLeft / timerTotal) } as CSSProperties}
                    role="timer"
                    aria-label={`${isAnswerTime ? "Cevap" : "Kelime"} için kalan süre: ${game.secondsLeft} saniye`}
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
          {notice && (
            <p className="feedback success-feedback" role="status">
              {notice}
            </p>
          )}
        </section>
      ) : ekran === "antrenman" && !room ? (
        <Antrenman istek={requestJson} onGeri={moduSec} />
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
                    const hayvan = karakterOku(player?.character);
                    return (
                      <li className="player-slot" key={index}>
                        <span
                          className={`player-avatar ${player?.isHost ? "is-host" : ""}`}
                        >
                          {hayvan ? (
                            <Karakter secim={hayvan} />
                          ) : player ? (
                            player.name.slice(0, 1).toLocaleUpperCase("tr-TR")
                          ) : (
                            "—"
                          )}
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
                <div className="leave-button">{ayrilDugmesi}</div>
              </>
            ) : ekran !== "oyun" ? (
              <ModSecimi
                onOyun={() => {
                  setErrorMessage("");
                  // Son seçilen karakter hatırlanır; ilk gelişte rastgele bir hayvan
                  setKarakter(
                    karakterOku(localStorage.getItem(KARAKTER_STORAGE_KEY)) ?? {
                      hayvan: Math.floor(Math.random() * HAYVANLAR.length),
                      bas: 0,
                      goz: 0,
                      boyun: 0,
                    },
                  );
                  setEkran("oyun");
                }}
                onAntrenman={() => {
                  setErrorMessage("");
                  setEkran("antrenman");
                }}
              />
            ) : (
              <>
                <div className="panel-heading">
                  <div>
                    <GeriDugmesi onGeri={moduSec} />
                    <h2 id="room-panel-title" className="mod-adi" aria-label="Dört">
                      <Taslar kelime="DÖRT" />
                    </h2>
                    <p className="panel-lead">4 kişilik oyun. Oda kur ya da kodla katıl.</p>
                  </div>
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

                <KarakterSec
                  secim={karakter}
                  onSec={(secim) => {
                    setKarakter(secim);
                    localStorage.setItem(KARAKTER_STORAGE_KEY, karakterYaz(secim));
                  }}
                />

                <NasilOynanir />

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
        </section>
      )}

      {kapanmaNedeni && (
        <OdaKapandi neden={kapanmaNedeni} onKapat={() => setKapanmaNedeni("")} />
      )}

      <footer className="footer" style={{ justifyContent: "center" }}>
        <span>harfiyen</span>
      </footer>
    </main>
  );
}
