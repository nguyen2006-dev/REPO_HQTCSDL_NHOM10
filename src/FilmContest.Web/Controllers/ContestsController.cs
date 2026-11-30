using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Authorization;
using FilmContest.Web.Services;
namespace FilmContest.Web.Controllers;
public sealed class ContestsController(Db db, IWebHostEnvironment environment, IConfiguration configuration):BaseController(db){
 public async Task<IActionResult> Index()=>View(await DB.Query("SELECT * FROM dbo.Contests WHERE Status<>'Draft' ORDER BY ContestId DESC"));
 public async Task<IActionResult> Detail(int id){
  var rows=await DB.Query("SELECT * FROM dbo.Contests WHERE ContestId=@id AND Status<>'Draft'",("@id",id));if(rows.Rows.Count==0)return NotFound();
  ViewBag.Categories=await DB.Query("SELECT * FROM dbo.Categories WHERE ContestId=@id",("@id",id));
  ViewBag.Criteria=await DB.Query("SELECT * FROM dbo.Criteria WHERE ContestId=@id",("@id",id));return View(rows);
 }
 [Authorize(Roles="Participant"),HttpPost]public async Task<IActionResult> Register(int id){await TryRun(async()=>{await DB.Exec("EXEC dbo.usp_RegisterContest @Actor,@Contest",("@Actor",Actor),("@Contest",id));});return RedirectToAction("Detail",new{id});}
 public async Task<IActionResult> Results(int id)
 {
  if (await DB.Scalar("SELECT ContestId FROM dbo.Contests WHERE ContestId=@id AND Status='Published'", ("@id", id)) is null)
   return NotFound();

  if (environment.IsDevelopment() && configuration.GetValue<int?>("Demo:PublicAiContestId") == id)
  {
   ViewBag.DemoAiResults = await DB.Query("""
    SELECT r.SubmissionId, r.Title,
           CASE WHEN tags.Status = 'Clear' THEN tags.Detail END AS Tags,
           detector.Status AS DetectorStatus
    FROM dbo.v_Rankings r
    LEFT JOIN dbo.AICheckResults tags ON tags.SubmissionId = r.SubmissionId AND tags.Kind = 'Tags'
    LEFT JOIN dbo.AICheckResults detector ON detector.SubmissionId = r.SubmissionId AND detector.Kind = 'GeneratedImage'
    WHERE r.ContestId = @id
    ORDER BY r.CategoryId, r.Position, r.SubmissionId
    """, ("@id", id));
   ViewBag.DemoReviewedTags = configuration.GetSection($"Demo:ReviewedTags:{id}").Get<Dictionary<string, string[]>>();
  }

  return View(await DB.Query("SELECT * FROM dbo.v_Rankings WHERE ContestId=@id ORDER BY CategoryId,Position", ("@id", id)));
 }
}
