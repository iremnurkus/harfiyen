using Harfiyen.Api.Models;
using Harfiyen.Api.Services;
using Microsoft.AspNetCore.Mvc;

namespace Harfiyen.Api.Controllers;

[ApiController]
[Route("api/rooms")]
public sealed class RoomsController(RoomRegistry rooms) : ControllerBase
{
    [HttpPost]
    [ProducesResponseType<RoomMembership>(StatusCodes.Status201Created)]
    [ProducesResponseType<ProblemDetails>(StatusCodes.Status400BadRequest)]
    public ActionResult<RoomMembership> CreateRoom(CreateRoomRequest request)
    {
        try
        {
            var membership = rooms.CreateRoom(request.PlayerName, request.Character);
            return CreatedAtAction(nameof(GetRoom), new { code = membership.RoomCode }, membership);
        }
        catch (ArgumentException exception)
        {
            return BadRequest(new ProblemDetails
            {
                Title = "Geçersiz oyuncu adı",
                Detail = exception.Message
            });
        }
        catch (InvalidOperationException exception)
        {
            return Conflict(new ProblemDetails
            {
                Title = "Oda oluşturulamadı",
                Detail = exception.Message
            });
        }
    }

    [HttpPost("{code}/players")]
    [ProducesResponseType<RoomMembership>(StatusCodes.Status201Created)]
    [ProducesResponseType<ProblemDetails>(StatusCodes.Status400BadRequest)]
    [ProducesResponseType<ProblemDetails>(StatusCodes.Status404NotFound)]
    [ProducesResponseType<ProblemDetails>(StatusCodes.Status409Conflict)]
    public ActionResult<RoomMembership> JoinRoom(string code, JoinRoomRequest request)
    {
        try
        {
            var membership = rooms.JoinRoom(code, request.PlayerName, request.Character);
            return CreatedAtAction(nameof(GetRoom), new { code = membership.RoomCode }, membership);
        }
        catch (ArgumentException exception)
        {
            return BadRequest(new ProblemDetails
            {
                Title = "Geçersiz oyuncu adı",
                Detail = exception.Message
            });
        }
        catch (KeyNotFoundException exception)
        {
            return NotFound(new ProblemDetails
            {
                Title = "Oda bulunamadı",
                Detail = exception.Message
            });
        }
        catch (InvalidOperationException exception)
        {
            return Conflict(new ProblemDetails
            {
                Title = "Odaya katılınamadı",
                Detail = exception.Message
            });
        }
    }

    [HttpGet("{code}")]
    [ProducesResponseType<RoomSnapshot>(StatusCodes.Status200OK)]
    [ProducesResponseType<ProblemDetails>(StatusCodes.Status404NotFound)]
    public ActionResult<RoomSnapshot> GetRoom(string code)
    {
        try
        {
            return Ok(rooms.GetSnapshot(code));
        }
        catch (KeyNotFoundException exception)
        {
            return NotFound(new ProblemDetails
            {
                Title = "Oda bulunamadı",
                Detail = exception.Message
            });
        }
    }
}
