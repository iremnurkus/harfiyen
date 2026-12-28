using Harfiyen.Api.Models;
using Harfiyen.Api.Services;
using Microsoft.AspNetCore.SignalR;

namespace Harfiyen.Api.Hubs;

public sealed class GameHub(
    RoomRegistry rooms,
    QuestionReports reports,
    IHubContext<GameHub> hubContext,
    ILogger<GameHub> logger) : Hub
{
    private const string RoomCodeKey = "roomCode";
    private const string PlayerIdKey = "playerId";
    private const string HostLeftMessage = "Oda sahibi ayrıldığı için oda kapandı.";

    public override async Task OnConnectedAsync()
    {
        var request = Context.GetHttpContext()?.Request;
        var roomCode = request?.Query["roomCode"].ToString();
        var playerIdText = request?.Query["playerId"].ToString();
        var playerToken = request?.Query["playerToken"].ToString();

        if (string.IsNullOrWhiteSpace(roomCode)
            || !Guid.TryParse(playerIdText, out var playerId)
            || string.IsNullOrWhiteSpace(playerToken))
        {
            Context.Abort();
            return;
        }

        var normalizedRoomCode = roomCode.Trim().ToUpperInvariant();
        RoomSnapshot snapshot;
        try
        {
            snapshot = rooms.Connect(normalizedRoomCode, playerId, playerToken, Context.ConnectionId);
        }
        catch (KeyNotFoundException)
        {
            Context.Abort();
            return;
        }
        catch (UnauthorizedAccessException)
        {
            Context.Abort();
            return;
        }

        Context.Items[RoomCodeKey] = normalizedRoomCode;
        Context.Items[PlayerIdKey] = playerId;
        await Groups.AddToGroupAsync(Context.ConnectionId, normalizedRoomCode);
        await Clients.Group(normalizedRoomCode).SendAsync("RoomUpdated", snapshot);
        WatchHostAbsence(normalizedRoomCode);

        // API yeniden başladıysa ve oda Supabase'den geri yüklendiyse oyun döngüsünü sürdür
        if (rooms.TryResumeLoop(normalizedRoomCode))
        {
            _ = Task.Run(() => TickLoop(normalizedRoomCode));
        }

        // Aktif oyun varsa yeni bağlanan oyuncuya da gönder
        var gameSnapshot = rooms.GetGameSnapshot(normalizedRoomCode);
        if (gameSnapshot is not null)
        {
            await Clients.Caller.SendAsync("GameUpdated", gameSnapshot);
        }

        await base.OnConnectedAsync();
    }

    public async Task SetReady(bool isReady)
    {
        var (roomCode, playerId) = GetMembership();
        var snapshot = rooms.SetReady(roomCode, playerId, isReady);
        await Clients.Group(roomCode).SendAsync("RoomUpdated", snapshot);
    }

    /// <summary>Oyuncu odadan ayrılır. Ayrılan oda sahibiyse oda kapanır ve herkes düşer.</summary>
    public async Task LeaveRoom()
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var result = rooms.LeaveRoom(roomCode, playerId);
            await Groups.RemoveFromGroupAsync(Context.ConnectionId, roomCode);

            if (result.RoomClosed)
            {
                await Clients.Group(roomCode).SendAsync("RoomClosed", HostLeftMessage);
                return;
            }

            if (result.Room is null)
                return;

            await Clients.Group(roomCode).SendAsync("RoomUpdated", result.Room);
            if (result.Game is not null)
                await Clients.Group(roomCode).SendAsync("GameUpdated", result.Game);
            await Clients.Group(roomCode).SendAsync("PlayerLeft", result.PlayerName);
        }
        catch (KeyNotFoundException ex)
        {
            throw new HubException(ex.Message);
        }
    }

    /// <summary>Teste özel bot oyuncuları ekler.</summary>
    public async Task AddTestBots()
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var snapshot = rooms.AddTestBots(roomCode, playerId);
            await Clients.Group(roomCode).SendAsync("RoomUpdated", snapshot);
        }
        catch (InvalidOperationException ex)
        {
            throw new HubException(ex.Message);
        }
    }

    /// <summary>Host oyunu başlatır.</summary>
    public async Task StartGame()
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var (roomSnapshot, gameSnapshot, shouldStartLoop) = rooms.StartGame(roomCode, playerId);
            await Clients.Group(roomCode).SendAsync("RoomUpdated", roomSnapshot);
            await Clients.Group(roomCode).SendAsync("GameUpdated", gameSnapshot);

            if (shouldStartLoop)
            {
                _ = Task.Run(() => TickLoop(roomCode));
            }
        }
        catch (InvalidOperationException ex)
        {
            throw new HubException(ex.Message);
        }
    }

    /// <summary>Sıradaki oyuncu panodan kutu seçer.</summary>
    public async Task SelectQuestion(int slotId)
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var gameSnapshot = rooms.SelectQuestion(roomCode, playerId, slotId);
            await hubContext.Clients.Group(roomCode).SendAsync("GameUpdated", gameSnapshot);
        }
        catch (InvalidOperationException ex)
        {
            throw new HubException(ex.Message);
        }
    }

    /// <summary>Oyuncu cevap gönderir.</summary>
    public async Task SubmitAnswer(string answer)
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var gameSnapshot = rooms.SubmitAnswer(roomCode, playerId, answer);
            await Clients.Group(roomCode).SendAsync("GameUpdated", gameSnapshot);
        }
        catch (InvalidOperationException ex)
        {
            throw new HubException(ex.Message);
        }
    }

    /// <summary>Oyuncu butona basar ve cevap hakkını alır.</summary>
    public async Task PressButton()
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var gameSnapshot = rooms.PressButton(roomCode, playerId);
            await Clients.Group(roomCode).SendAsync("GameUpdated", gameSnapshot);
        }
        catch (InvalidOperationException ex)
        {
            throw new HubException(ex.Message);
        }
    }

    /// <summary>Host sonraki tura geçiş yapar.</summary>
    public async Task StartNextRound()
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var (gameSnapshot, shouldStartLoop) = rooms.StartNextRound(roomCode, playerId);
            await Clients.Group(roomCode).SendAsync("GameUpdated", gameSnapshot);
            if (shouldStartLoop)
            {
                _ = Task.Run(() => TickLoop(roomCode));
            }
        }
        catch (InvalidOperationException ex)
        {
            throw new HubException(ex.Message);
        }
    }

    /// <summary>Oyuncu, sorulmuş bir sorudaki hatayı bildirir.</summary>
    public async Task ReportQuestion(int round, int slotId, string reason, string? note)
    {
        var (roomCode, playerId) = GetMembership();
        try
        {
            var target = rooms.GetReportTarget(roomCode, playerId, round, slotId);
            await reports.SaveAsync(target, reason, note);
        }
        catch (Exception ex) when (ex is InvalidOperationException or ArgumentException or KeyNotFoundException)
        {
            throw new HubException(ex.Message);
        }
    }

    public override async Task OnDisconnectedAsync(Exception? exception)
    {
        if (Context.Items.TryGetValue(RoomCodeKey, out var roomValue)
            && roomValue is string roomCode
            && Context.Items.TryGetValue(PlayerIdKey, out var playerValue)
            && playerValue is Guid playerId)
        {
            var snapshot = rooms.Disconnect(roomCode, playerId, Context.ConnectionId);
            if (snapshot is not null)
            {
                await Clients.Group(roomCode).SendAsync("RoomUpdated", snapshot);
                WatchHostAbsence(roomCode);
            }
        }

        await base.OnDisconnectedAsync(exception);
    }

    // ─── Oda sahibinin bağlantısı ────────────────────────────────────────────

    /// <summary>Oda sahibi bağlı değilse bekler; süre dolana kadar dönmezse odayı herkes için kapatır.</summary>
    private void WatchHostAbsence(string roomCode)
    {
        if (rooms.GetHostAbsentSince(roomCode) is not DateTime absentSince)
            return;

        _ = Task.Run(async () =>
        {
            try
            {
                var remaining = absentSince + RoomRegistry.HostAbsenceLimit - DateTime.UtcNow;
                if (remaining > TimeSpan.Zero)
                    await Task.Delay(remaining);

                if (rooms.CloseIfHostStillAbsent(roomCode, absentSince))
                    await hubContext.Clients.Group(roomCode).SendAsync("RoomClosed", HostLeftMessage);
            }
            catch (Exception ex)
            {
                logger.LogWarning(ex, "Sahibi dönmeyen oda kapatılamadı: {RoomCode}", roomCode);
            }
        });
    }

    // ─── Tick döngüsü ────────────────────────────────────────────────────────

    /// <summary>
    /// Oyun süresi dolduğunda faz geçişlerini (harf açma, soru atlama) tetikler.
    /// Her oda için ayrı bir Task çalışır.
    /// </summary>
    private async Task TickLoop(string roomCode)
    {
        while (true)
        {
            await Task.Delay(500);
            try
            {
                var (snapshot, isFinished) = rooms.Tick(roomCode);
                if (snapshot is not null)
                {
                    await hubContext.Clients.Group(roomCode).SendAsync("GameUpdated", snapshot);
                }

                if (isFinished)
                    break;
            }
            catch (Exception ex)
            {
                logger.LogWarning(ex, "TickLoop hatası: {RoomCode}", roomCode);
                break;
            }
        }
    }

    // ─── Yardımcı ─────────────────────────────────────────────────────────────

    private (string RoomCode, Guid PlayerId) GetMembership()
    {
        if (Context.Items.TryGetValue(RoomCodeKey, out var roomValue)
            && roomValue is string roomCode
            && Context.Items.TryGetValue(PlayerIdKey, out var playerValue)
            && playerValue is Guid playerId)
        {
            return (roomCode, playerId);
        }

        throw new HubException("Oda üyeliği doğrulanamadı.");
    }
}
