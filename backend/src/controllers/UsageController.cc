#include "UsageController.h"

#include <drogon/drogon.h>
#include <trantor/net/EventLoop.h>
#include <algorithm>
#include <cctype>
#include <sstream>

namespace lab
{
namespace
{
using Callback = std::function<void(const drogon::HttpResponsePtr &)>;

void respond(const Callback &callback, int status, const Json::Value &body)
{
    auto response = drogon::HttpResponse::newHttpJsonResponse(body);
    response->setStatusCode(static_cast<drogon::HttpStatusCode>(status));
    response->addHeader("Cache-Control", "no-store");
    callback(response);
}

void error(const Callback &callback, int status, const std::string &message)
{
    Json::Value body;
    body["message"] = message;
    respond(callback, status, body);
}

void usage(const drogon::orm::DbClientPtr &database,
           const drogon::HttpRequestPtr &request, Callback callback,
           const std::string &reservationId, bool start)
{
    const auto user = request->session()->get<Json::Value>("user");
    if (user.isNull()) { error(callback, 401, "请先登录后登记或查询使用记录。"); return; }
    if (user["role"] != "student" && user["role"] != "teacher")
    { error(callback, 403, "仅学生和教师可以登记或查询本人的使用记录。"); return; }
    if (reservationId.empty() || reservationId.size() > 18 ||
        !std::all_of(reservationId.begin(), reservationId.end(), [](unsigned char c) { return std::isdigit(c); }))
    { error(callback, 400, "预约编号无效。"); return; }

    Json::Value data(Json::objectValue);
    if (start)
    {
        const auto body = request->getJsonObject();
        if (!body || !body->isObject() || !(*body)["participants"].isArray() ||
            !(*body)["operators"].isArray() ||
            (body->isMember("started_at") && !(*body)["started_at"].isString()))
        { error(callback, 400, "请提交到场人员、设备操作者列表及有效的实际开始时间。"); return; }
        if ((*body)["confirmed"] != Json::Value(true))
        { error(callback, 400, "请核对设备、预约时段及实际使用信息后确认开始。"); return; }
        data = *body;
    }
    const auto success = [callback](const drogon::orm::Result &rows) {
            if (rows.empty()) { error(callback, 404, "未找到本人的该预约记录。"); return; }
            Json::Value result;
            Json::CharReaderBuilder reader;
            std::string errors;
            std::istringstream stream(rows[0]["result"].as<std::string>());
            Json::parseFromStream(reader, stream, &result, &errors);
            const auto status = result["http_status"].asInt();
            result.removeMember("http_status");
            result["timezone"] = "Asia/Shanghai";
            respond(callback, status, result);
        };
    const auto failure = [callback](const drogon::orm::DrogonDbException &) {
            error(callback, 503, "使用登记服务暂不可用，请先查询原记录再重试。");
        };
    if (start)
    {
        Json::StreamWriterBuilder writer;
        database->execSqlAsync("SELECT start_reservation_usage($1,$2,$3,$4::JSONB)::TEXT AS result",
            success, failure, reservationId, user["role"].asString(), user["id"].asString(),
            Json::writeString(writer, data));
    }
    else
    {
        database->execSqlAsync(R"SQL(
            SELECT jsonb_build_object('http_status',200,'usage',usage_record_details(b.id),
                'resources',(SELECT jsonb_agg(jsonb_build_object(
                    'id',r.id::text,'type',r.type,'code',r.code,'name',r.name,'status',r.status,
                    'laboratory',jsonb_build_object('id',l.id::text,'code',l.code,'name',l.name,'status',l.status)
                ) ORDER BY r.type DESC,r.code)
                FROM (
                    SELECT l.id,l.code,l.name,l.status,'laboratory' AS type
                    UNION ALL SELECT e.id,e.code,e.name,e.status,'equipment' FROM equipment e
                    WHERE e.laboratory_id=l.id AND (b.equipment_id IS NULL OR e.id=b.equipment_id)
                ) r))::TEXT AS result
            FROM reservations b
            LEFT JOIN equipment booked ON booked.id=b.equipment_id
            JOIN laboratories l ON l.id=COALESCE(b.laboratory_id,booked.laboratory_id)
            WHERE b.id=$1 AND
                (($2='student' AND b.student_id=$3) OR ($2='teacher' AND b.local_account_id=$3))
                AND (($2='student' AND EXISTS(SELECT 1 FROM students WHERE id=$3)) OR
                     ($2='teacher' AND EXISTS(SELECT 1 FROM local_accounts WHERE id=$3 AND role='teacher')))
        )SQL", success, failure, reservationId, user["role"].asString(), user["id"].asString());
    }
}
}

void registerUsageController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerBeginningAdvice([database] {
        drogon::app().getLoop()->runEvery(10.0, [database] {
            database->execSqlAsync("SELECT notify_overtime_usage()",
                [](const drogon::orm::Result &) {},
                [](const drogon::orm::DrogonDbException &error) {
                    LOG_ERROR << "Unable to record overtime usage notifications: " << error.base().what();
                });
        });
    });
    drogon::app().registerHandler("/api/reservations/{1}/usage",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            usage(database, request, std::move(callback), id, request->method() == drogon::Post);
        }, {drogon::Get, drogon::Post});
}
}
