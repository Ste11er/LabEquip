#include "ReservationController.h"
#include "lib/Date.h"

#include <drogon/drogon.h>
#include <algorithm>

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
}

void registerReservationController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerHandler("/api/reservations/equipment",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            const auto user = request->session()->get<Json::Value>("user");
            if (user.isNull()) { error(callback, 401, "请先登录后预约。"); return; }
            if (user["role"] != "student" && user["role"] != "teacher")
            {
                error(callback, 403, "仅学生和教师可以预约设备。"); return;
            }
            const auto payload = request->getJsonObject();
            if (!payload || !payload->isObject() || !(*payload)["equipment_id"].isString() ||
                !(*payload)["date"].isString() || !(*payload)["start_minute"].isInt() ||
                !(*payload)["end_minute"].isInt())
            {
                error(callback, 400, "请提供设备编号、日期和整数起止分钟。"); return;
            }
            const auto id = (*payload)["equipment_id"].asString();
            const auto date = (*payload)["date"].asString();
            const auto start = (*payload)["start_minute"].asInt();
            const auto end = (*payload)["end_minute"].asInt();
            if (id.empty() || id.size() > 18 ||
                !std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); }) ||
                !validDate(date) || start < 0 || end > 1440 || start >= end || start % 30 || end % 30)
            {
                error(callback, 400, "请选择同一天内有效的日期和 30 分钟整倍数时段。"); return;
            }
            database->execSqlAsync("SELECT * FROM book_equipment($1,$2,$3,$4,$5,$6)",
                [callback, id, date, start, end](const drogon::orm::Result &rows) {
                    const auto row = rows[0];
                    const auto status = row["http_status"].as<int>();
                    Json::Value body;
                    body["message"] = row["message"].as<std::string>();
                    if (status == 201)
                    {
                        auto &reservation = body["reservation"];
                        reservation["id"] = row["reservation_id"].as<std::string>();
                        reservation["equipment_id"] = id;
                        reservation["date"] = date;
                        reservation["start_minute"] = start;
                        reservation["end_minute"] = end;
                        reservation["status"] = "confirmed";
                    }
                    respond(callback, status, body);
                },
                [callback](const drogon::orm::DrogonDbException &) {
                    error(callback, 503, "预约服务暂不可用，请刷新时段确认状态后重试。");
                }, id, user["role"].asString(), user["id"].asString(), date, start, end);
        }, {drogon::Post});
}
}
