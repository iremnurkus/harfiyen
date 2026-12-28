using System.Collections.Concurrent;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Harfiyen.Api.Models;

namespace Harfiyen.Api.Services;

public sealed class RoomRegistry
{
    private const int RoomCapacity = 4;
    private const int RoomCodeLength = 6;
    private const int MaxRoomCodeAttempts = 32;
    private const int MaxPlayerNameLength = 20;
    private const string RoomCodeCharacters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

    // Oyun kuralları
    private const int TotalRounds = 2;               // 1. Tur: 4-8 harf, 2. Tur: 9-15 harf
    private const int QuestionDurationSeconds = 60;   // Kelime başına genel süre (biri cevap verirken durur)
    private const int TurnDurationSeconds = 10;       // Sıradaki oyuncunun cevap süresi
    private const int ButtonDurationSeconds = 10;     // Butona basanın cevap süresi
    private const int LastRevealWeight = 3;           // Harf aralıklarının hızlanması: küçüldükçe son harfler daha hızlı açılır
    private const int ResultDisplaySeconds = 4;       // Doğru cevabın ekranda kalma süresi
    private const int PointsPerClosedLetter = 10;     // Kapalı harf × 10 = puan

    /// <summary>Oda sahibi bu süre boyunca bağlı değilse ayrılmış sayılır. Sayfa yenileme ve kısa kopmalar odayı kapatmaz.</summary>
    public static readonly TimeSpan HostAbsenceLimit = TimeSpan.FromMinutes(3);

    private readonly ConcurrentDictionary<string, RoomState> _rooms = new();
    private readonly QuestionBank _questionBank;

    public RoomRegistry(QuestionBank questionBank)
    {
        _questionBank = questionBank;
    }

    // ─── Lobi ────────────────────────────────────────────────────────────────

    public RoomMembership CreateRoom(string playerName, string? character = null)
    {
        var name = ValidatePlayerName(playerName);

        for (var attempt = 0; attempt < MaxRoomCodeAttempts; attempt++)
        {
            var code = GenerateRoomCode();
            var registration = CreatePlayer(name, isHost: true, character);
            var player = registration.Player;
            var room = new RoomState(code, [player]);

            if (_rooms.TryAdd(code, room))
            {
                return CreateMembership(room, player, registration.Token);
            }
        }

        throw new InvalidOperationException("Oda kodu oluşturulamadı. Lütfen tekrar deneyin.");
    }

    public RoomMembership JoinRoom(string roomCode, string playerName, string? character = null)
    {
        var name = ValidatePlayerName(playerName);
        var room = FindRoom(roomCode);

        lock (room.SyncRoot)
        {
            if (room.Game is not null)
            {
                throw new InvalidOperationException("Oyun zaten başladı. Bu odaya katılamazsın.");
            }

            if (room.Players.Count >= RoomCapacity)
            {
                throw new InvalidOperationException("Bu oda dolu.");
            }

            var registration = CreatePlayer(name, isHost: false, character);
            var player = registration.Player;
            room.Players.Add(player);
            return CreateMembership(room, player, registration.Token);
        }
    }

    public RoomSnapshot GetSnapshot(string roomCode)
    {
        var room = FindRoom(roomCode);

        lock (room.SyncRoot)
        {
            return CreateRoomSnapshot(room);
        }
    }

    public RoomSnapshot Connect(
        string roomCode,
        Guid playerId,
        string playerToken,
        string connectionId)
    {
        var room = FindRoom(roomCode);

        lock (room.SyncRoot)
        {
            var player = FindPlayer(room, playerId);
            if (!VerifyToken(player.TokenHash, playerToken))
            {
                throw new UnauthorizedAccessException("Oyuncu oturumu doğrulanamadı.");
            }

            player.ConnectionIds.Add(connectionId);
            UpdateHostPresence(room);
            return CreateRoomSnapshot(room);
        }
    }

    public RoomSnapshot SetReady(string roomCode, Guid playerId, bool isReady)
    {
        var room = FindRoom(roomCode);

        lock (room.SyncRoot)
        {
            var player = FindPlayer(room, playerId);
            player.IsReady = isReady;
            return CreateRoomSnapshot(room);
        }
    }

    public RoomSnapshot AddTestBots(string roomCode, Guid requesterId)
    {
        var room = FindRoom(roomCode);

        lock (room.SyncRoot)
        {
            var requester = FindPlayer(room, requesterId);
            if (!requester.IsHost)
                throw new InvalidOperationException("Yalnızca oda sahibi bot ekleyebilir.");

            if (room.Game is not null)
                throw new InvalidOperationException("Oyun başlamışken bot eklenemez.");

            string[] botNames = ["Bot Can", "Bot Zeynep", "Bot Emre", "Bot Elif"];
            var botIndex = 0;

            while (room.Players.Count < RoomCapacity && botIndex < botNames.Length)
            {
                var candidateName = botNames[botIndex++];
                if (room.Players.Any(p => p.Name == candidateName))
                    continue;

                var reg = CreatePlayer(
                    candidateName, isHost: false, RandomCharacter(room.Players), isBot: true);
                var botPlayer = reg.Player;
                botPlayer.IsReady = true;
                botPlayer.ConnectionIds.Add("bot-conn-" + botPlayer.Id);
                room.Players.Add(botPlayer);
            }

            return CreateRoomSnapshot(room);
        }
    }

    public RoomSnapshot? Disconnect(string roomCode, Guid playerId, string connectionId)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
        {
            return null;
        }

        lock (room.SyncRoot)
        {
            var player = room.Players.FirstOrDefault(candidate => candidate.Id == playerId);
            if (player is null || !player.ConnectionIds.Remove(connectionId))
            {
                return null;
            }

            UpdateHostPresence(room);
            return CreateRoomSnapshot(room);
        }
    }

    // ─── Odadan Ayrılma ──────────────────────────────────────────────────────

    /// <summary>
    /// Oyuncuyu odadan çıkarır. Oda sahibi ayrılırsa oda herkes için kapanır.
    /// Oyun bittiyse oda değişmez, kalanlar sonuçlara bakmaya devam eder.
    /// </summary>
    public LeaveResult LeaveRoom(string roomCode, Guid playerId)
    {
        var room = FindRoom(roomCode);

        lock (room.SyncRoot)
        {
            var player = FindPlayer(room, playerId);
            var game = room.Game;

            if (game?.Phase == GamePhase.GameOver)
                return new LeaveResult(player.Name, false, null, null);

            if (player.IsHost)
            {
                RemoveRoom(room.Code);
                return new LeaveResult(player.Name, true, null, null);
            }

            if (game is not null)
                RemoveFromGame(game, playerId, DateTime.UtcNow);
            room.Players.Remove(player);

            return new LeaveResult(
                player.Name,
                false,
                CreateRoomSnapshot(room),
                game is null ? null : CreateGameSnapshot(room, game));
        }
    }

    /// <summary>Oda sahibi şu an bağlı değilse bağlantısının koptuğu an, bağlıysa null.</summary>
    public DateTime? GetHostAbsentSince(string roomCode)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
            return null;

        lock (room.SyncRoot)
        {
            return room.HostAbsentSince;
        }
    }

    /// <summary>Oda sahibi verilen andan beri hiç dönmediyse odayı kapatır. Oda kapandıysa true döner.</summary>
    public bool CloseIfHostStillAbsent(string roomCode, DateTime absentSince)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
            return false;

        lock (room.SyncRoot)
        {
            return room.HostAbsentSince == absentSince
                && room.Game?.Phase != GamePhase.GameOver
                && RemoveRoom(room.Code);
        }
    }

    private static void UpdateHostPresence(RoomState room)
    {
        var isHostConnected = room.Players.Any(p => p.IsHost && p.ConnectionIds.Count > 0);
        room.HostAbsentSince = isHostConnected ? null : room.HostAbsentSince ?? DateTime.UtcNow;
    }

    /// <summary>Ayrılan oyuncuyu sıradan çıkarır; cevap hakkı ondaysa soru diğer oyuncularla devam eder.</summary>
    private static void RemoveFromGame(GameState game, Guid playerId, DateTime now)
    {
        var index = game.PlayerOrder.IndexOf(playerId);
        var isTurnPlayer = index == game.TurnPlayerIndex;

        if (game.Phase == GamePhase.TurnActive && isTurnPlayer)
        {
            EndAnswerTime(game, now);
            game.Phase = GamePhase.ButtonRace;
            game.PhaseDeadline = NextRevealAt(game);
        }
        else if (game.Phase == GamePhase.Answering && game.WhoPressed == playerId)
        {
            EndAnswerTime(game, now);
            game.Phase = GamePhase.LetterReveal;
            game.PhaseDeadline = NextRevealAt(game);
            game.WhoPressed = null;
        }

        game.PlayerOrder.RemoveAt(index);

        // Seçim sırası ondaysa hemen sonraki oyuncuya geçer. Soru sürüyorsa sıra soru bitince
        // bir ilerleyeceği için bir geriden başlatılır, böylece kimse atlanmaz.
        if (index < game.TurnPlayerIndex || (isTurnPlayer && game.Phase != GamePhase.SelectingQuestion))
            game.TurnPlayerIndex--;
        var count = game.PlayerOrder.Count;
        game.TurnPlayerIndex = (game.TurnPlayerIndex + count) % count;
    }

    // ─── Oyun Başlatma ───────────────────────────────────────────────────────

    public (RoomSnapshot Room, GameSnapshot Game, bool ShouldStartLoop) StartGame(string roomCode, Guid requesterId)
    {
        var room = FindRoom(roomCode);

        lock (room.SyncRoot)
        {
            var requester = FindPlayer(room, requesterId);
            if (!requester.IsHost)
                throw new InvalidOperationException("Yalnızca oda sahibi oyunu başlatabilir.");

            if (room.Players.Count < RoomCapacity)
                throw new InvalidOperationException("Oyun başlamak için 4 oyuncu gerekiyor.");

            if (!room.Players.All(p => p.IsReady))
                throw new InvalidOperationException("Tüm oyuncular hazır olmalı.");

            if (room.Game is not null)
                return (CreateRoomSnapshot(room), CreateGameSnapshot(room, room.Game), false);

            var round1Questions = _questionBank.GetBoardQuestions(1);
            var game = new GameState(room.Players.Select(p => p.Id).ToList(), round1Questions);
            room.Game = game;
            room.IsLoopRunning = true;

            return (CreateRoomSnapshot(room), CreateGameSnapshot(room, game), true);
        }
    }

    public GameSnapshot? GetGameSnapshot(string roomCode)
    {
        var room = FindRoom(roomCode);
        lock (room.SyncRoot)
        {
            if (room.Game is null) return null;
            return CreateGameSnapshot(room, room.Game);
        }
    }

    // ─── Pano / Harf Seçimi ──────────────────────────────────────────────────

    /// <summary>
    /// Sıradaki oyuncu panodan bir harf/puan kutusu seçer.
    /// </summary>
    public GameSnapshot SelectQuestion(string roomCode, Guid playerId, int slotId)
    {
        var room = FindRoom(roomCode);
        lock (room.SyncRoot)
        {
            var game = RequireGame(room);
            var requestingPlayer = FindPlayer(room, playerId);

            if (game.Phase != GamePhase.SelectingQuestion)
                throw new InvalidOperationException("Şu an harf seçimi yapılamaz.");

            if (!requestingPlayer.IsAdmin && game.TurnPlayerId != playerId)
                throw new InvalidOperationException("Harf seçme sırası sende değil.");

            var slot = game.BoardSlots.FirstOrDefault(s => s.SlotId == slotId);
            if (slot is null)
                throw new InvalidOperationException("Geçersiz kutu seçimi.");

            if (slot.IsResolved)
                throw new InvalidOperationException("Bu kutu zaten çözüldü.");

            StartQuestion(game, slot, DateTime.UtcNow);

            return CreateGameSnapshot(room, game);
        }
    }

    // ─── Oyun Akışı & Cevap Kontrolü ──────────────────────────────────────────

    public GameSnapshot SubmitAnswer(string roomCode, Guid playerId, string answer)
    {
        var room = FindRoom(roomCode);
        lock (room.SyncRoot)
        {
            var game = RequireGame(room);
            var requestingPlayer = FindPlayer(room, playerId);

            if (ExpireQuestionIfNeeded(game, DateTime.UtcNow))
                return CreateGameSnapshot(room, game);

            if (game.Phase is not (GamePhase.TurnActive or GamePhase.Answering))
                throw new InvalidOperationException("Şu an cevap verilemez.");

            var expectedPlayer = game.Phase == GamePhase.Answering ? game.WhoPressed : game.TurnPlayerId;
            if (!requestingPlayer.IsAdmin && expectedPlayer != playerId)
                throw new InvalidOperationException("Sıra sende değil.");

            var question = game.CurrentQuestion;
            if (question is null)
                throw new InvalidOperationException("Aktif soru bulunamadı.");

            var normalizedGiven = NormalizeAnswer(answer);
            var normalizedCorrect = NormalizeAnswer(question.Answer);
            var correct = normalizedCorrect == normalizedGiven;

            EndAnswerTime(game, DateTime.UtcNow);

            if (correct)
            {
                var slot = game.CurrentSlotIndex.HasValue
                    ? game.BoardSlots.FirstOrDefault(s => s.SlotId == game.CurrentSlotIndex.Value)
                    : null;
                var earnedPoints = slot is null
                    ? question.TotalLetters * 10
                    : Math.Max(
                        0,
                        slot.Points - Math.Max(0, question.OpenLetterCount - 1) * PointsPerClosedLetter);
                game.Scores[playerId] += earnedPoints;

                question.RevealAll();

                var player = FindPlayer(room, playerId);
                game.LastResult = new QuestionResultDto(question.Answer, player.Name, earnedPoints, true);
                game.Phase = GamePhase.QuestionResult;
                game.PhaseDeadline = DateTime.UtcNow.AddSeconds(ResultDisplaySeconds);
                game.WhoPressed = null;

                return CreateGameSnapshot(room, game);
            }
            else
            {
                // Yanlış cevap: Puan düşmez (PDF kuralı)
                if (game.Phase == GamePhase.TurnActive)
                {
                    // Sıradaki oyuncu bilemedi -> Butona basma yarışı başlar
                    game.Phase = GamePhase.ButtonRace;
                    game.PhaseDeadline = NextRevealAt(game);
                    game.WhoPressed = null;
                }
                else
                {
                    // Butona basan bilemedi -> Butonlar tekrar açılır, harf açma sayacı devam eder
                    game.Phase = GamePhase.LetterReveal;
                    game.PhaseDeadline = NextRevealAt(game);
                    game.WhoPressed = null;
                }

                return CreateGameSnapshot(room, game);
            }
        }
    }

    public GameSnapshot PressButton(string roomCode, Guid playerId)
    {
        var room = FindRoom(roomCode);
        lock (room.SyncRoot)
        {
            var game = RequireGame(room);
            var requestingPlayer = FindPlayer(room, playerId);

            if (ExpireQuestionIfNeeded(game, DateTime.UtcNow))
                return CreateGameSnapshot(room, game);

            if (game.Phase is not (GamePhase.ButtonRace or GamePhase.LetterReveal))
                throw new InvalidOperationException("Şu an butona basılamaz.");

            game.Phase = GamePhase.Answering;
            game.WhoPressed = playerId;
            StartAnswerTime(game, DateTime.UtcNow, ButtonDurationSeconds);
            return CreateGameSnapshot(room, game);
        }
    }

    public (GameSnapshot? Snapshot, bool IsFinished) Tick(string roomCode)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
            return (null, true);

        lock (room.SyncRoot)
        {
            var game = room.Game;
            if (game is null)
                return (null, true);

            if (game.Phase is GamePhase.GameOver or GamePhase.RoundEnd)
            {
                room.IsLoopRunning = false;
                return (CreateGameSnapshot(room, game), true);
            }

            if (game.Phase == GamePhase.Lobby)
                return (CreateGameSnapshot(room, game), false);

            if (game.Phase == GamePhase.SelectingQuestion)
            {
                var turnPlayer = FindPlayer(room, game.TurnPlayerId);
                if (!turnPlayer.IsBot)
                    return (CreateGameSnapshot(room, game), false);

                var firstAvailableSlot = game.BoardSlots.FirstOrDefault(slot => !slot.IsResolved)
                    ?? throw new InvalidOperationException("Botun seçeceği açık harf kutusu bulunamadı.");
                StartQuestion(game, firstAvailableSlot, DateTime.UtcNow);
                return (CreateGameSnapshot(room, game), false);
            }

            var now = DateTime.UtcNow;
            if (ExpireQuestionIfNeeded(game, now))
            {
                return (CreateGameSnapshot(room, game), false);
            }

            if (now < game.PhaseDeadline)
            {
                // Süre henüz dolmadı: istemcideki saniye sayacını senkronize tut
                return (CreateGameSnapshot(room, game), false);
            }

            // Süre doldu: Faza göre akışı ilerlet
            switch (game.Phase)
            {
                case GamePhase.QuestionResult:
                    // Sonuç gösterme süresi doldu -> Soruyu çözüldü yap ve panoya/sonraki tura geç
                    ResolveCurrentQuestionAndNext(room, game);
                    break;

                case GamePhase.TurnActive:
                    // Sıradaki oyuncunun 10 sn doldu -> Buton basma yarışı
                    EndAnswerTime(game, now);
                    game.Phase = GamePhase.ButtonRace;
                    game.PhaseDeadline = NextRevealAt(game);
                    game.WhoPressed = null;
                    break;

                case GamePhase.ButtonRace:
                    // İlk harfin zamanı geldi, kimse basmadı -> Rastgele ilk harfi aç
                    RevealRandomLetter(room, game);
                    break;

                case GamePhase.LetterReveal:
                    // Sıradaki harfin zamanı geldi -> Rastgele bir harf daha aç
                    RevealRandomLetter(room, game);
                    break;

                case GamePhase.Answering:
                    // Butona basan 10 sn içinde cevap vermedi -> Harf açmaya devam
                    EndAnswerTime(game, now);
                    game.Phase = GamePhase.LetterReveal;
                    game.PhaseDeadline = NextRevealAt(game);
                    game.WhoPressed = null;
                    break;
            }

            var isFinished = game.Phase is GamePhase.GameOver or GamePhase.RoundEnd;
            if (isFinished)
            {
                room.IsLoopRunning = false;
            }
            return (CreateGameSnapshot(room, game), isFinished);
        }
    }

    // ─── Yardımcı Metodlar ───────────────────────────────────────────────────

    private void StartQuestion(GameState game, BoardSlotState slot, DateTime startedAt)
    {
        game.CurrentSlotIndex = slot.SlotId;
        game.Phase = GamePhase.TurnActive;
        game.QuestionDeadline = startedAt.AddSeconds(QuestionDurationSeconds);
        StartAnswerTime(game, startedAt, TurnDurationSeconds);
        game.WhoPressed = null;
        game.LastResult = null;

        game.AskedAnswers.Add(slot.Question.Answer);
        _questionBank.MarkAsked(slot.Question.Answer, startedAt);
    }

    /// <summary>Bir oyuncu cevap verirken yalnızca kendi süresi işler, kelimenin genel süresi durur.</summary>
    private static bool IsAnswerTime(GameState game) =>
        game.Phase is GamePhase.TurnActive or GamePhase.Answering;

    /// <summary>Kişisel cevap süresini başlatır ve genel süreyi aynı miktarda ileri atarak durdurur.</summary>
    private static void StartAnswerTime(GameState game, DateTime now, int seconds)
    {
        game.PhaseDeadline = now.AddSeconds(seconds);
        game.QuestionDeadline += TimeSpan.FromSeconds(seconds);
    }

    /// <summary>
    /// Kişisel cevap süresini bitirir. Kullanılmayan kısım genel süreden geri alınır, böylece genel süre
    /// durduğu yerden devam eder. PhaseDeadline ve Phase değiştirilmeden önce çağrılmalıdır.
    /// </summary>
    private static void EndAnswerTime(GameState game, DateTime now)
    {
        game.QuestionDeadline -= game.PhaseDeadline - now;
    }

    private static bool ExpireQuestionIfNeeded(GameState game, DateTime now)
    {
        if (IsAnswerTime(game)
            || game.Phase is GamePhase.QuestionResult or GamePhase.RoundEnd or GamePhase.GameOver
            || game.QuestionDeadline is not DateTime deadline
            || now < deadline)
        {
            return false;
        }

        var question = game.CurrentQuestion
            ?? throw new InvalidOperationException("Süresi dolan aktif soru bulunamadı.");

        question.RevealAll();
        game.LastResult = new QuestionResultDto(question.Answer, null, 0, false);
        game.Phase = GamePhase.QuestionResult;
        game.PhaseDeadline = now.AddSeconds(ResultDisplaySeconds);
        game.WhoPressed = null;
        return true;
    }

    /// <summary>
    /// Sıradaki harfin açılacağı an. Harfler genel süreye giderek kısalan aralıklarla yayılır ve son harf
    /// süre biterken açılır. Zaman QuestionDeadline'a göre hesaplandığından, biri cevap verirken harfler de durur.
    /// </summary>
    private static DateTime NextRevealAt(GameState game)
    {
        var question = game.CurrentQuestion;
        if (question is null || game.QuestionDeadline is not DateTime deadline)
            throw new InvalidOperationException("Harf açılacak aktif soru bulunamadı.");

        var closed = question.ClosedLetterCount;
        // Soru başlarken yalnızca seçilen harf açıktır
        var closedAtStart = Math.Max(question.TotalLetters - 1, closed);
        if (closed <= 1)
            return deadline;

        var remainingShare = RevealWeight(closed - 1) / RevealWeight(closedAtStart);
        return deadline.AddSeconds(-QuestionDurationSeconds * remainingShare);
    }

    /// <summary>Son n harfin aralıklarının toplam ağırlığı: 3 + 4 + 5 + ...</summary>
    private static double RevealWeight(int letters) =>
        letters * (LastRevealWeight + (letters - 1) / 2.0);

    private static void RevealRandomLetter(RoomState room, GameState game)
    {
        var question = game.CurrentQuestion;
        if (question is null) return;

        var closedIndices = question.GetClosedLetterIndices();

        if (closedIndices.Count > 0)
        {
            var randomIndex = closedIndices[RandomNumberGenerator.GetInt32(closedIndices.Count)];
            question.RevealedMask[randomIndex] = true;
        }

        var remainingClosed = question.GetClosedLetterIndices();
        if (remainingClosed.Count == 0)
        {
            // Tüm harfler açıldı ve kimse bilemedi -> Puan 0, soru kapanır
            question.RevealAll();
            game.LastResult = new QuestionResultDto(question.Answer, null, 0, false);
            game.Phase = GamePhase.QuestionResult;
            game.PhaseDeadline = DateTime.UtcNow.AddSeconds(ResultDisplaySeconds);
            game.WhoPressed = null;
            return;
        }

        game.Phase = GamePhase.LetterReveal;
        game.PhaseDeadline = NextRevealAt(game);
        game.WhoPressed = null;
    }

    private static void ResolveCurrentQuestionAndNext(RoomState room, GameState game)
    {
        if (game.CurrentSlotIndex.HasValue)
        {
            var slot = game.BoardSlots.FirstOrDefault(s => s.SlotId == game.CurrentSlotIndex.Value);
            if (slot is not null)
            {
                slot.IsResolved = true;
            }
        }

        game.CurrentSlotIndex = null;
        game.QuestionDeadline = null;
        game.LastResult = null;
        game.WhoPressed = null;

        // Panodaki tüm kutular çözüldü mü?
        if (game.BoardSlots.All(s => s.IsResolved))
        {
            if (game.Round < TotalRounds)
            {
                game.Phase = GamePhase.RoundEnd;
            }
            else
            {
                game.Phase = GamePhase.GameOver;
            }
        }
        else
        {
            // Sıra bir sonraki oyuncuya geçer ve panodan seçim beklenir
            game.TurnPlayerIndex = (game.TurnPlayerIndex + 1) % game.PlayerOrder.Count;
            game.Phase = GamePhase.SelectingQuestion;
            game.PhaseDeadline = DateTime.UtcNow.AddSeconds(30); // 30 sn pano seçim süresi
        }
    }

    public (GameSnapshot Game, bool ShouldStartLoop) StartNextRound(string roomCode, Guid requesterId)
    {
        var room = FindRoom(roomCode);
        lock (room.SyncRoot)
        {
            var requester = FindPlayer(room, requesterId);
            if (!requester.IsHost)
                throw new InvalidOperationException("Yalnızca oda sahibi turu başlatabilir.");

            var game = RequireGame(room);
            if (game.Phase != GamePhase.RoundEnd)
                throw new InvalidOperationException("Tur henüz bitmedi.");

            game.Round++;
            var round2Questions = _questionBank.GetBoardQuestions(2);
            game.LoadRound(round2Questions);
            game.TurnPlayerIndex = 0;
            game.Phase = GamePhase.SelectingQuestion;
            game.PhaseDeadline = DateTime.UtcNow.AddSeconds(30);
            game.WhoPressed = null;
            game.LastResult = null;
            room.IsLoopRunning = true;

            return (CreateGameSnapshot(room, game), true);
        }
    }

    // ─── Hata Bildirimi ──────────────────────────────────────────────────────

    /// <summary>
    /// Bildirilecek soruyu verir. Yalnızca bu turda sorulmuş kutular bildirilebilir.
    /// Bir oyuncunun aynı soruya ikinci bildirimi ilkinin yerine geçer.
    /// </summary>
    public ReportTarget GetReportTarget(string roomCode, Guid playerId, int round, int slotId)
    {
        var room = FindRoom(roomCode);
        lock (room.SyncRoot)
        {
            var game = RequireGame(room);
            var player = FindPlayer(room, playerId);
            var slot = game.Round == round
                ? game.BoardSlots.FirstOrDefault(s => s.SlotId == slotId)
                : null;
            if (slot is null || !(slot.IsResolved || slot.SlotId == game.CurrentSlotIndex))
                throw new InvalidOperationException("Bu soru artık oyunda değil.");

            return new ReportTarget(
                $"oda:{playerId:N}:{round}:{slotId}",
                slot.Question.Definition,
                slot.Question.Answer,
                player.Name,
                room.Code);
        }
    }

    // ─── Snapshot Üretimi ────────────────────────────────────────────────────

    private static RoomSnapshot CreateRoomSnapshot(RoomState room)
    {
        var players = room.Players
            .Select((player, index) => new PlayerSnapshot(
                player.Id,
                player.Name,
                index + 1,
                player.IsHost,
                player.IsReady,
                player.ConnectionIds.Count > 0,
                player.IsAdmin,
                player.Character))
            .ToArray();

        return new RoomSnapshot(room.Code, RoomCapacity, players);
    }

    private static GameSnapshot CreateGameSnapshot(RoomState room, GameState game)
    {
        QuestionDto? questionDto = null;
        var currentQ = game.CurrentQuestion;
        if (currentQ is not null)
        {
            var letters = currentQ.Answer
                .Select((ch, i) =>
                {
                    if (ch == ' ') return " ";
                    return currentQ.RevealedMask[i] ? ch.ToString() : "";
                })
                .ToArray();

            questionDto = new QuestionDto(
                game.CurrentSlotIndex ?? 0,
                currentQ.Definition,
                letters,
                currentQ.OpenLetterCount,
                currentQ.TotalLetters);
        }

        // Biri cevap verirken onun süresi, diğer anlarda kelimenin genel süresi gösterilir
        var countdownDeadline = IsAnswerTime(game)
            ? game.PhaseDeadline
            : game.QuestionDeadline ?? game.PhaseDeadline;
        var secondsLeft = Math.Max(0, (int)Math.Ceiling((countdownDeadline - DateTime.UtcNow).TotalSeconds));

        var scores = room.Players
            .Select(p => new ScoreDto(p.Id, p.Name, game.Scores.GetValueOrDefault(p.Id)))
            .ToArray();

        Guid? activePlayerId = game.Phase switch
        {
            GamePhase.SelectingQuestion => game.TurnPlayerId,
            GamePhase.TurnActive => game.TurnPlayerId,
            GamePhase.Answering => game.WhoPressed,
            _ => null
        };

        var boardDtos = game.BoardSlots
            .Select(s => new BoardSlotDto(s.SlotId, s.Letter, s.LetterCount, s.Points, s.IsResolved))
            .ToArray();

        return new GameSnapshot(
            room.Code,
            game.Phase,
            game.Round,
            game.CurrentSlotIndex ?? 0,
            questionDto,
            activePlayerId,
            secondsLeft,
            scores,
            boardDtos,
            game.LastResult);
    }

    // ─── Yardımcı Kontroller ──────────────────────────────────────────────────

    private static GameState RequireGame(RoomState room)
    {
        return room.Game ?? throw new InvalidOperationException("Oyun henüz başlamadı.");
    }

    private RoomState FindRoom(string roomCode)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
        {
            throw new KeyNotFoundException("Oda bulunamadı.");
        }

        return room;
    }

    private static PlayerState FindPlayer(RoomState room, Guid playerId)
    {
        return room.Players.FirstOrDefault(player => player.Id == playerId)
            ?? throw new KeyNotFoundException("Oyuncu bu odada bulunamadı.");
    }

    private static string ValidatePlayerName(string playerName)
    {
        var name = playerName?.Trim();
        if (string.IsNullOrWhiteSpace(name)
            || name.Length > MaxPlayerNameLength
            || name.Any(char.IsControl))
        {
            throw new ArgumentException(
                $"Oyuncu adı 1-{MaxPlayerNameLength} karakter olmalı ve kontrol karakteri içermemelidir.",
                nameof(playerName));
        }

        return name;
    }

    private static string NormalizeRoomCode(string roomCode)
    {
        return roomCode.Trim().ToUpperInvariant();
    }

    public static string NormalizeAnswer(string answer)
    {
        if (string.IsNullOrWhiteSpace(answer)) return string.Empty;

        return answer.Trim().ToUpperInvariant()
            .Replace(" ", "")
            .Replace("İ", "I")
            .Replace("Ş", "S")
            .Replace("Ğ", "G")
            .Replace("Ü", "U")
            .Replace("Ö", "O")
            .Replace("Ç", "C");
    }

    private static string GenerateRoomCode()
    {
        return string.Create(RoomCodeLength, RoomCodeCharacters, static (span, characters) =>
        {
            for (var index = 0; index < span.Length; index++)
            {
                span[index] = characters[RandomNumberGenerator.GetInt32(characters.Length)];
            }
        });
    }

    // İstemcideki Karakter.tsx listeleriyle aynı olmalı: hayvan sayısı, sonra baş/göz/boyun aksesuarları ("yok" dahil)
    private static readonly int[] CharacterOptionCounts = [16, 9, 7, 6];

    private static bool IsValidCharacter(string? character)
    {
        if (character is null || character.Length > 11)
            return false;

        var parts = character.Split('-');
        return parts.Length == CharacterOptionCounts.Length
            && parts.Zip(CharacterOptionCounts).All(pair =>
                pair.First.Length is 1 or 2
                && pair.First.All(char.IsAsciiDigit)
                && int.Parse(pair.First) < pair.Second);
    }

    /// <summary>Botlar için odada kullanılmayan bir hayvan ve rastgele aksesuarlar.</summary>
    private static string RandomCharacter(IEnumerable<PlayerState> players)
    {
        var used = players.Select(p => p.Character?.Split('-')[0]).ToHashSet();
        var free = Enumerable.Range(0, CharacterOptionCounts[0])
            .Where(animal => !used.Contains(animal.ToString()))
            .ToArray();
        var accessories = CharacterOptionCounts.Skip(1).Select(count => Random.Shared.Next(count));
        return string.Join('-', accessories.Prepend(free[Random.Shared.Next(free.Length)]));
    }

    private static PlayerRegistration CreatePlayer(
        string name, bool isHost, string? character, bool isBot = false)
    {
        var token = Convert.ToBase64String(RandomNumberGenerator.GetBytes(32))
            .TrimEnd('=')
            .Replace('+', '-')
            .Replace('/', '_');
        var tokenHash = SHA256.HashData(Encoding.UTF8.GetBytes(token));

        return new PlayerRegistration(
            new PlayerState(
                Guid.NewGuid(),
                name,
                isHost,
                string.Equals(name, "admin", StringComparison.OrdinalIgnoreCase),
                isBot,
                tokenHash)
            {
                Character = IsValidCharacter(character) ? character : null
            },
            token);
    }

    private static bool VerifyToken(byte[] tokenHash, string token)
    {
        if (string.IsNullOrWhiteSpace(token))
        {
            return false;
        }

        var candidateHash = SHA256.HashData(Encoding.UTF8.GetBytes(token));
        return CryptographicOperations.FixedTimeEquals(tokenHash, candidateHash);
    }

    private static RoomMembership CreateMembership(
        RoomState room,
        PlayerState player,
        string playerToken)
    {
        return new RoomMembership(
            room.Code,
            player.Id,
            playerToken,
            CreateRoomSnapshot(room));
    }

    // ─── Durum Sınıfları ─────────────────────────────────────────────────────


    // ─── Kalıcılık (Supabase: harfiyen_odalar) ──────────────────────────────

    private static readonly JsonSerializerOptions PersistJsonOptions = new(JsonSerializerDefaults.Web)
    {
        Converters = { new JsonStringEnumConverter() }
    };

    public IReadOnlyList<string> RoomCodes => _rooms.Keys.ToList();

    /// <summary>Odanın tüm durumunu JSON olarak verir (bağlantı kimlikleri hariç).</summary>
    public (string Json, bool GameStarted)? ExportRoom(string roomCode)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
            return null;

        lock (room.SyncRoot)
        {
            var game = room.Game;
            var persisted = new PersistedRoom(
                room.Code,
                room.Players.Select(p => new PersistedPlayer(
                    p.Id, p.Name, p.IsHost, p.IsAdmin, p.IsBot, p.TokenHash, p.IsReady, p.Character)).ToList(),
                game is null
                    ? null
                    : new PersistedGame(
                        game.Round,
                        game.CurrentSlotIndex,
                        game.TurnPlayerIndex,
                        game.Phase,
                        game.QuestionDeadline,
                        game.PhaseDeadline,
                        game.WhoPressed,
                        new Dictionary<Guid, int>(game.Scores),
                        game.PlayerOrder.ToList(),
                        game.LastResult,
                        game.BoardSlots.Select(slot => new PersistedSlot(
                            slot.SlotId,
                            slot.Letter,
                            slot.LetterCount,
                            slot.Points,
                            slot.IsResolved,
                            slot.Question.Definition,
                            slot.Question.Answer,
                            slot.Question.RevealedMask.ToArray())).ToList(),
                        game.AskedAnswers.ToList()));

            return (JsonSerializer.Serialize(persisted, PersistJsonOptions), game is not null);
        }
    }

    /// <summary>Supabase'den okunan odayı belleğe geri koyar. savedAt: odanın son kaydedildiği an.</summary>
    public void RestoreRoom(string json, DateTime savedAt)
    {
        var persisted = JsonSerializer.Deserialize<PersistedRoom>(json, PersistJsonOptions)
            ?? throw new InvalidOperationException("Oda kaydı okunamadı.");

        var players = persisted.Players.Select(p =>
        {
            var player = new PlayerState(p.Id, p.Name, p.IsHost, p.IsAdmin, p.IsBot, p.TokenHash)
            {
                IsReady = p.IsReady,
                Character = p.Character
            };
            if (p.IsBot)
                player.ConnectionIds.Add("bot-conn-" + p.Id);
            return player;
        }).ToList();

        var room = new RoomState(persisted.Code, players);

        if (persisted.Game is { } g)
        {
            var slots = g.Slots.Select(slot =>
            {
                var state = new BoardSlotState(
                    slot.SlotId,
                    slot.Letter,
                    slot.LetterCount,
                    slot.Points,
                    new QuestionEntry(slot.Definition, slot.Answer, slot.RevealedMask));
                state.IsResolved = slot.IsResolved;
                return state;
            }).ToList();

            room.Game = new GameState(g.PlayerOrder, g.Scores, slots)
            {
                Round = g.Round,
                CurrentSlotIndex = g.CurrentSlotIndex,
                TurnPlayerIndex = g.TurnPlayerIndex,
                Phase = g.Phase,
                QuestionDeadline = g.QuestionDeadline,
                PhaseDeadline = g.PhaseDeadline,
                WhoPressed = g.WhoPressed,
                LastResult = g.LastResult
            };

            // Yeniden başlatmada son sorulanlar unutulmasın (eski kayıtlarda bu liste yoktur)
            foreach (var answer in g.AskedAnswers ?? [])
            {
                room.Game.AskedAnswers.Add(answer);
                _questionBank.MarkAsked(answer, savedAt);
            }

            room.SuspendedAt = savedAt;
        }

        _rooms[room.Code] = room;
    }

    /// <summary>
    /// Geri yüklenmiş ve döngüsü durmuş bir oyunu sürdürür: süreleri bekleme kadar ileri kaydırır.
    /// true dönerse çağıran tick döngüsünü başlatmalıdır.
    /// </summary>
    public bool TryResumeLoop(string roomCode)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
            return false;

        lock (room.SyncRoot)
        {
            var game = room.Game;
            if (game is null || room.IsLoopRunning || room.SuspendedAt is not DateTime suspendedAt)
                return false;

            room.SuspendedAt = null;
            if (game.Phase is GamePhase.GameOver or GamePhase.RoundEnd or GamePhase.Lobby)
                return false;

            var pause = DateTime.UtcNow - suspendedAt;
            if (pause > TimeSpan.Zero)
            {
                game.PhaseDeadline += pause;
                if (game.QuestionDeadline is DateTime questionDeadline)
                    game.QuestionDeadline = questionDeadline + pause;
            }

            room.IsLoopRunning = true;
            return true;
        }
    }

    public bool RemoveRoom(string roomCode) => _rooms.TryRemove(NormalizeRoomCode(roomCode), out _);

    public bool HasConnectedPlayers(string roomCode)
    {
        if (!_rooms.TryGetValue(NormalizeRoomCode(roomCode), out var room))
            return false;

        lock (room.SyncRoot)
        {
            return room.Players.Any(p => !p.IsBot && p.ConnectionIds.Count > 0);
        }
    }

    private sealed record PersistedRoom(string Code, List<PersistedPlayer> Players, PersistedGame? Game);

    private sealed record PersistedPlayer(
        Guid Id, string Name, bool IsHost, bool IsAdmin, bool IsBot, byte[] TokenHash, bool IsReady,
        string? Character = null);

    private sealed record PersistedGame(
        int Round,
        int? CurrentSlotIndex,
        int TurnPlayerIndex,
        GamePhase Phase,
        DateTime? QuestionDeadline,
        DateTime PhaseDeadline,
        Guid? WhoPressed,
        Dictionary<Guid, int> Scores,
        List<Guid> PlayerOrder,
        QuestionResultDto? LastResult,
        List<PersistedSlot> Slots,
        List<string>? AskedAnswers = null);

    private sealed record PersistedSlot(
        int SlotId,
        string Letter,
        int LetterCount,
        int Points,
        bool IsResolved,
        string Definition,
        string Answer,
        bool[] RevealedMask);

    // ─── İç Durum ───────────────────────────────────────────────────────────

    private sealed class RoomState(string code, List<PlayerState> players)
    {
        public string Code { get; } = code;
        public List<PlayerState> Players { get; } = players;
        public object SyncRoot { get; } = new();
        public GameState? Game { get; set; }
        public bool IsLoopRunning { get; set; }
        // Geri yüklenen oyunlarda, son kaydın zamanı. İlk oyuncu bağlanınca süreler bu kadar ileri kaydırılır.
        public DateTime? SuspendedAt { get; set; }
        // Oda sahibinin son bağlantısının koptuğu an; bağlıyken null
        public DateTime? HostAbsentSince { get; set; }
    }

    private sealed class GameState
    {
        public int Round { get; set; } = 1;
        public List<BoardSlotState> BoardSlots { get; private set; } = [];
        public int? CurrentSlotIndex { get; set; }
        public int TurnPlayerIndex { get; set; } = 0;
        public GamePhase Phase { get; set; } = GamePhase.SelectingQuestion;
        public DateTime? QuestionDeadline { get; set; }
        public DateTime PhaseDeadline { get; set; }
        public Guid? WhoPressed { get; set; }
        public Dictionary<Guid, int> Scores { get; }
        public List<Guid> PlayerOrder { get; }
        public QuestionResultDto? LastResult { get; set; }
        public List<string> AskedAnswers { get; } = [];

        public Guid TurnPlayerId => PlayerOrder[TurnPlayerIndex % PlayerOrder.Count];

        public QuestionEntry? CurrentQuestion =>
            CurrentSlotIndex.HasValue
                ? BoardSlots.FirstOrDefault(s => s.SlotId == CurrentSlotIndex.Value)?.Question
                : null;

        public GameState(
            List<Guid> playerOrder,
            IReadOnlyList<(string Letter, QuestionItem Question)> roundBoard)
        {
            PlayerOrder = playerOrder;
            Scores = playerOrder.ToDictionary(id => id, _ => 0);
            PhaseDeadline = DateTime.UtcNow.AddSeconds(30);
            LoadRound(roundBoard);
        }

        // Supabase'den geri yükleme için
        public GameState(List<Guid> playerOrder, Dictionary<Guid, int> scores, List<BoardSlotState> boardSlots)
        {
            PlayerOrder = playerOrder;
            Scores = scores;
            BoardSlots = boardSlots;
        }

        public void LoadRound(IReadOnlyList<(string Letter, QuestionItem Question)> roundBoard)
        {
            BoardSlots = roundBoard
                .Select((item, index) => new BoardSlotState(
                    index,
                    item.Letter,
                    item.Question.LetterCount,
                    item.Question.Points,
                    new QuestionEntry(item.Question.Definition, item.Question.Answer, item.Letter)))
                .ToList();
            CurrentSlotIndex = null;
            QuestionDeadline = null;
        }
    }

    private sealed class BoardSlotState(
        int slotId,
        string letter,
        int letterCount,
        int points,
        QuestionEntry question)
    {
        public int SlotId { get; } = slotId;
        public string Letter { get; } = letter;
        public int LetterCount { get; } = letterCount;
        public int Points { get; } = points;
        public QuestionEntry Question { get; } = question;
        public bool IsResolved { get; set; }
    }

    private sealed class QuestionEntry
    {
        public string Definition { get; }
        public string Answer { get; }
        public bool[] RevealedMask { get; }

        public int TotalLetters => Answer.Count(ch => ch != ' ');
        public int OpenLetterCount => Answer.Where((ch, i) => ch != ' ' && RevealedMask[i]).Count();
        public int ClosedLetterCount => TotalLetters - OpenLetterCount;

        public QuestionEntry(string definition, string answer, string revealedLetter)
        {
            Definition = definition;
            Answer = answer.Trim().ToUpperInvariant();
            RevealedMask = new bool[Answer.Length];
            var revealedSelectedLetter = false;

            for (var i = 0; i < Answer.Length; i++)
            {
                if (Answer[i] == ' ')
                {
                    RevealedMask[i] = true;
                }
                else if (!revealedSelectedLetter &&
                    string.Equals(Answer[i].ToString(), revealedLetter, StringComparison.Ordinal))
                {
                    RevealedMask[i] = true;
                    revealedSelectedLetter = true;
                }
            }
        }

        // Supabase'den geri yükleme için
        public QuestionEntry(string definition, string answer, bool[] revealedMask)
        {
            Definition = definition;
            Answer = answer;
            RevealedMask = revealedMask.Length == answer.Length ? revealedMask : new bool[answer.Length];
        }

        public List<int> GetClosedLetterIndices()
        {
            var list = new List<int>();
            for (var i = 0; i < Answer.Length; i++)
            {
                if (Answer[i] != ' ' && !RevealedMask[i])
                {
                    list.Add(i);
                }
            }
            return list;
        }

        public void RevealAll()
        {
            Array.Fill(RevealedMask, true);
        }
    }

    private sealed class PlayerState(
        Guid id,
        string name,
        bool isHost,
        bool isAdmin,
        bool isBot,
        byte[] tokenHash)
    {
        public Guid Id { get; } = id;
        public string Name { get; } = name;
        public bool IsHost { get; } = isHost;
        public bool IsAdmin { get; } = isAdmin;
        public bool IsBot { get; } = isBot;
        public byte[] TokenHash { get; } = tokenHash;
        public bool IsReady { get; set; }
        public string? Character { get; init; }
        public HashSet<string> ConnectionIds { get; } = [];
    }

    private sealed record PlayerRegistration(PlayerState Player, string Token);
}
