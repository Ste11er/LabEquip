#include "ReservationController.h"
#include "lib/Date.h"

#include <drogon/drogon.h>
#include <algorithm>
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

std::string clockTime(int minute)
{
    const auto hour = minute / 60;
    return (hour < 10 ? "0" : "") + std::to_string(hour) +
           (minute % 60 == 0 ? ":00" : ":30");
}

void managedReservations(const drogon::orm::DbClientPtr &database,
                         const drogon::HttpRequestPtr &request, Callback callback,
                         const std::string &labId)
{
    const auto user = request->session()->get<Json::Value>("user");
    if (user.isNull()) { error(callback, 401, "请先登录后查询预约安排。"); return; }
    if (user["role"] != "administrator")
    { error(callback, 403, "仅管理员可以查询实验室预约安排。"); return; }
    const auto numericId = [](const std::string &value) {
        return !value.empty() && value.size() <= 18 &&
            std::all_of(value.begin(),value.end(),[](unsigned char c) { return std::isdigit(c); });
    };
    const auto date = request->getParameter("date");
    const auto equipment = request->getParameter("equipment_id");
    const auto status = request->getParameter("status");
    if (!numericId(labId) || (!equipment.empty() && !numericId(equipment)) ||
        (!date.empty() && !validDate(date)) ||
        (!status.empty() && status != "confirmed" && status != "cancelled"))
    { error(callback, 400, "实验室、设备、日期或状态筛选无效。"); return; }
    database->execSqlAsync(R"SQL(
        WITH management_scope AS (
            SELECT EXISTS(SELECT 1 FROM administrator_labs m JOIN local_accounts a ON a.id=m.account_id
                WHERE a.id=$1 AND a.role='administrator' AND m.lab_id=$2) AS allowed
        )
        SELECT allowed, COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                'id',b.id::TEXT,'date',b.booking_date::TEXT,
                'start_minute',b.start_minute,'end_minute',b.end_minute,
                'start_time',lpad((b.start_minute/60)::TEXT,2,'0')||':'||lpad((b.start_minute%60)::TEXT,2,'0'),
                'end_time',lpad((b.end_minute/60)::TEXT,2,'0')||':'||lpad((b.end_minute%60)::TEXT,2,'0'),
                'status',b.status,'purpose',b.purpose,'participants',b.participants,
                'can_cancel',false,'cancellation_block_reason','管理查询入口不提供本人取消操作',
                'resource',jsonb_build_object('type',CASE WHEN b.equipment_id IS NULL THEN 'laboratory' ELSE 'equipment' END,
                    'id',COALESCE(e.id,l.id)::TEXT,'code',COALESCE(e.code,l.code),'name',COALESCE(e.name,l.name),'location',l.location,
                    'laboratory',jsonb_build_object('id',l.id::TEXT,'code',l.code,'name',l.name)),
                'owner',jsonb_build_object('role',CASE WHEN b.student_id IS NULL THEN 'teacher' ELSE 'student' END,
                    'id',COALESCE(b.student_id,b.local_account_id)::TEXT,'account',COALESCE(s.campus_id,a.account),'name',COALESCE(s.name,a.name)),
                'cancellation',CASE WHEN b.status='cancelled' THEN jsonb_build_object('source',b.cancellation_source,
                    'reason',b.cancellation_reason,'cancelled_at',to_char(b.cancelled_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')) ELSE NULL END
            ) ORDER BY b.booking_date DESC,b.start_minute DESC,b.id DESC)
            FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
            JOIN laboratories l ON l.id=COALESCE(b.laboratory_id,e.laboratory_id)
            LEFT JOIN students s ON s.id=b.student_id LEFT JOIN local_accounts a ON a.id=b.local_account_id
            WHERE management_scope.allowed AND l.id=$2 AND ($3='' OR b.booking_date::TEXT=$3)
                AND ($4='' OR (EXISTS(SELECT 1 FROM equipment target WHERE target.id::TEXT=$4 AND target.laboratory_id=$2)
                    AND (b.equipment_id::TEXT=$4 OR b.laboratory_id=$2)))
                AND ($5='' OR b.status=$5)
        ),'[]'::JSONB)::TEXT AS reservations FROM management_scope
    )SQL",
        [callback](const drogon::orm::Result &rows) {
            if (!rows[0]["allowed"].as<bool>())
            { error(callback, 403, "无该实验室管理权限。"); return; }
            Json::Value body; body["timezone"] = "Asia/Shanghai";
            Json::CharReaderBuilder reader; std::string errors;
            std::istringstream stream(rows[0]["reservations"].as<std::string>());
            Json::parseFromStream(reader,stream,&body["reservations"],&errors);
            respond(callback,200,body);
        }, [callback](const drogon::orm::DrogonDbException &) {
            error(callback,503,"实验室预约安排暂不可用，请稍后重试。");
        },user["id"].asString(),labId,date,equipment,status);
}

void myReservations(const drogon::orm::DbClientPtr &database,
                    const drogon::HttpRequestPtr &request, Callback callback,
                    const std::string &id = "")
{
    const auto user = request->session()->get<Json::Value>("user");
    if (user.isNull()) { error(callback, 401, "请先登录后查询本人预约。"); return; }
    if (user["role"] != "student" && user["role"] != "teacher")
    {
        error(callback, 403, "此入口仅供学生和教师查询本人预约。"); return;
    }
    if (!id.empty() && (id.size() > 18 ||
        !std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); })))
    {
        error(callback, 400, "预约编号无效。"); return;
    }
    database->execSqlAsync(R"SQL(
        SELECT b.id, b.booking_date, b.start_minute, b.end_minute, b.status,
               b.purpose, b.participants::TEXT AS participants, b.cancellation_source, b.cancellation_reason,
               to_char(b.cancelled_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS') AS cancelled_at,
               CASE WHEN b.equipment_id IS NULL THEN 'laboratory' ELSE 'equipment' END AS resource_type,
               COALESCE(e.id,l.id) AS resource_id, COALESCE(e.code,l.code) AS resource_code,
               COALESCE(e.name,l.name) AS resource_name, l.id AS laboratory_id,
               l.code AS laboratory_code, l.name AS laboratory_name, l.location,
               (b.booking_date+b.start_minute*interval '1 minute')
                   AT TIME ZONE 'Asia/Shanghai' > clock_timestamp() AS future,
               EXISTS(SELECT 1 FROM usage_records u WHERE u.reservation_id=b.id) AS has_usage
        FROM reservations b LEFT JOIN equipment e ON e.id=b.equipment_id
        JOIN laboratories l ON l.id=COALESCE(b.laboratory_id,e.laboratory_id)
        WHERE (($1='student' AND b.student_id=$2) OR ($1='teacher' AND b.local_account_id=$2))
              AND ($3='' OR b.id::text=$3)
        ORDER BY b.booking_date DESC, b.start_minute DESC, b.id DESC
    )SQL",
        [callback, id](const drogon::orm::Result &rows) {
            if (!id.empty() && rows.empty())
            {
                error(callback, 404, "未找到本人的该预约记录。"); return;
            }
            Json::Value reservations(Json::arrayValue);
            Json::Value notifications(Json::arrayValue);
            for (const auto &row : rows)
            {
                Json::Value item;
                item["id"] = row["id"].as<std::string>();
                item["date"] = row["booking_date"].as<std::string>();
                item["purpose"] = row["purpose"].as<std::string>();
                Json::CharReaderBuilder reader; std::string errors;
                std::istringstream stream(row["participants"].as<std::string>());
                Json::parseFromStream(reader,stream,&item["participants"],&errors);
                item["start_minute"] = row["start_minute"].as<int>();
                item["end_minute"] = row["end_minute"].as<int>();
                item["start_time"] = clockTime(item["start_minute"].asInt());
                item["end_time"] = clockTime(item["end_minute"].asInt());
                item["status"] = row["status"].as<std::string>();
                const auto future = row["future"].as<bool>();
                const auto used = row["has_usage"].as<bool>();
                item["can_cancel"] = item["status"] == "confirmed" && future && !used;
                if (item["status"] == "cancelled") item["cancellation_block_reason"] = "预约已取消";
                else if (!future) item["cancellation_block_reason"] = "已到预约开始时间，不能取消";
                else if (used) item["cancellation_block_reason"] = "已登记使用，不能取消";
                else item["cancellation_block_reason"] = "";
                auto &resource = item["resource"];
                resource["type"] = row["resource_type"].as<std::string>();
                resource["id"] = row["resource_id"].as<std::string>();
                resource["code"] = row["resource_code"].as<std::string>();
                resource["name"] = row["resource_name"].as<std::string>();
                resource["location"] = row["location"].as<std::string>();
                resource["laboratory"]["id"] = row["laboratory_id"].as<std::string>();
                resource["laboratory"]["code"] = row["laboratory_code"].as<std::string>();
                resource["laboratory"]["name"] = row["laboratory_name"].as<std::string>();
                item["cancellation"] = Json::Value();
                if (item["status"] == "cancelled")
                {
                    auto &cancellation = item["cancellation"];
                    cancellation["source"] = row["cancellation_source"].isNull() ?
                        Json::Value() : Json::Value(row["cancellation_source"].as<std::string>());
                    cancellation["reason"] = row["cancellation_reason"].as<std::string>();
                    cancellation["cancelled_at"] = row["cancelled_at"].isNull() ?
                        Json::Value() : Json::Value(row["cancelled_at"].as<std::string>());
                    if (cancellation["source"] == "system")
                    {
                        Json::Value notification;
                        notification["reservation_id"] = item["id"];
                        notification["resource_name"] = resource["name"];
                        notification["date"] = item["date"];
                        notification["start_time"] = item["start_time"];
                        notification["end_time"] = item["end_time"];
                        notification["reason"] = cancellation["reason"];
                        notification["cancelled_at"] = cancellation["cancelled_at"];
                        notifications.append(notification);
                    }
                }
                reservations.append(item);
            }
            Json::Value body;
            body["timezone"] = "Asia/Shanghai";
            if (id.empty())
            {
                body["reservations"] = reservations;
                body["notifications"] = notifications;
            }
            else body["reservation"] = reservations[0];
            respond(callback, 200, body);
        },
        [callback](const drogon::orm::DrogonDbException &) {
            error(callback, 503, "本人预约查询暂不可用，请稍后重试。");
        }, user["role"].asString(), user["id"].asString(), id);
}
}

void registerReservationController(const drogon::orm::DbClientPtr &database)
{
    drogon::app().registerHandler("/api/admin/labs/{1}/reservations",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            managedReservations(database,request,std::move(callback),id);
        }, {drogon::Get});
    drogon::app().registerHandler("/api/reservations/{1}/cancel",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            const auto user = request->session()->get<Json::Value>("user");
            if (user.isNull()) { error(callback, 401, "请先登录后取消预约。"); return; }
            if (user["role"] != "student" && user["role"] != "teacher")
            {
                error(callback, 403, "仅学生和教师可以取消本人预约。"); return;
            }
            if (id.empty() || id.size() > 18 ||
                !std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); }))
            {
                error(callback, 400, "预约编号无效。"); return;
            }
            const auto body = request->getJsonObject();
            if (!body || !body->isObject() || (body->isMember("reason") && !(*body)["reason"].isString()))
            {
                error(callback, 400, "请提交 JSON 对象，取消原因应为文字。"); return;
            }
            const auto reason = body->isMember("reason") ? (*body)["reason"].asString() : "";
            database->execSqlAsync("SELECT * FROM cancel_reservation($1,$2,$3,$4)",
                [callback, id](const drogon::orm::Result &rows) {
                    const auto row = rows[0];
                    const auto status = row["http_status"].as<int>();
                    Json::Value result;
                    result["message"] = row["message"].as<std::string>();
                    if (status == 200)
                    {
                        result["reservation"]["id"] = id;
                        result["reservation"]["status"] = "cancelled";
                    }
                    respond(callback, status, result);
                },
                [callback](const drogon::orm::DrogonDbException &) {
                    error(callback, 503, "取消服务暂不可用，请刷新本人预约确认状态后重试。");
                }, id, user["role"].asString(), user["id"].asString(), reason);
        }, {drogon::Post});
    drogon::app().registerHandler("/api/reservations/me",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            myReservations(database, request, std::move(callback));
        }, {drogon::Get});
    drogon::app().registerHandler("/api/reservations/{1}",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback, std::string id) {
            myReservations(database, request, std::move(callback), id);
        }, {drogon::Get});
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
    drogon::app().registerHandler("/api/reservations/laboratory",
        [database](const drogon::HttpRequestPtr &request, Callback &&callback) {
            const auto user = request->session()->get<Json::Value>("user");
            if (user.isNull()) { error(callback, 401, "请先登录后预约。"); return; }
            if (user["role"] != "student" && user["role"] != "teacher")
            {
                error(callback, 403, "仅学生和教师可以预约实验室。"); return;
            }
            const auto payload = request->getJsonObject();
            if (!payload || !payload->isObject() || !(*payload)["laboratory_id"].isString() ||
                !(*payload)["purpose"].isString() || !(*payload)["participants"].isArray() ||
                !(*payload)["date"].isString() || !(*payload)["start_minute"].isInt() ||
                !(*payload)["end_minute"].isInt())
            {
                error(callback, 400, "请提供实验室编号、用途、参与者列表、日期和整数起止分钟。"); return;
            }
            for (const auto &person : (*payload)["participants"])
            {
                if (!person.isObject() || !person["role"].isString() || !person["account"].isString() ||
                    (person["role"] != "student" && person["role"] != "teacher"))
                { error(callback, 400, "请填写参与者身份及学号或教师账号。"); return; }
            }
            const auto id = (*payload)["laboratory_id"].asString();
            const auto date = (*payload)["date"].asString();
            const auto start = (*payload)["start_minute"].asInt();
            const auto end = (*payload)["end_minute"].asInt();
            if (id.empty() || id.size() > 18 ||
                !std::all_of(id.begin(), id.end(), [](unsigned char c) { return std::isdigit(c); }) ||
                !validDate(date) || start < 0 || end > 1440 || start >= end || start % 30 || end % 30)
            {
                error(callback, 400, "请选择同一天内有效的日期和 30 分钟整倍数时段。"); return;
            }
            database->execSqlAsync("SELECT * FROM book_laboratory($1,$2,$3,$4,$5,$6,$7,$8::jsonb)",
                [callback, id, date, start, end](const drogon::orm::Result &rows) {
                    const auto row = rows[0];
                    const auto status = row["http_status"].as<int>();
                    Json::Value body;
                    body["message"] = row["message"].as<std::string>();
                    if (status == 201)
                    {
                        auto &reservation = body["reservation"];
                        reservation["id"] = row["reservation_id"].as<std::string>();
                        reservation["laboratory_id"] = id;
                        reservation["date"] = date;
                        reservation["start_minute"] = start;
                        reservation["end_minute"] = end;
                        reservation["status"] = "confirmed";
                        Json::Value details; Json::CharReaderBuilder reader; std::string errors;
                        std::istringstream stream(row["booking"].as<std::string>());
                        Json::parseFromStream(reader,stream,&details,&errors);
                        reservation["purpose"] = details["purpose"];
                        reservation["participants"] = details["participants"];
                    }
                    respond(callback, status, body);
                },
                [callback](const drogon::orm::DrogonDbException &) {
                    error(callback, 503, "预约服务暂不可用，请刷新时段确认状态后重试。");
                }, id, user["role"].asString(), user["id"].asString(), date, start, end,
                (*payload)["purpose"].asString(), (*payload)["participants"].toStyledString());
        }, {drogon::Post});
}
}
