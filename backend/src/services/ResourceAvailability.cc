#include "ResourceAvailability.h"

namespace lab
{
namespace
{
std::string clockTime(int minute)
{
    const auto hour = minute / 60;
    return (hour < 10 ? "0" : "") + std::to_string(hour) +
           (minute % 60 == 0 ? ":00" : ":30");
}
}

void loadResourceAvailability(const drogon::orm::DbClientPtr &database,
                              const std::string &type, const std::string &id,
                              const std::string &date, const std::string &role,
                              const std::string &userId, const std::string &rescheduleId,
                              std::function<void(const Json::Value &)> success,
                              std::function<void()> failure)
{
    database->execSqlAsync(R"SQL(
        WITH resources AS (
            SELECT 'laboratory' AS type, l.id, l.code, l.name, l.location, l.purpose, l.status,
                   l.id AS laboratory_id, l.code AS laboratory_code, l.name AS laboratory_name,
                   l.status AS laboratory_status, l.access_requirement, l.responsible_person,
                   ''::TEXT AS model, NULL::TEXT AS purchased_on, NULL::TEXT AS accepted_on,
                   '实际设备操作者须分别满足所用设备的资格要求' AS qualification_requirement
            FROM laboratories l
            UNION ALL
            SELECT 'equipment', e.id, e.code, e.name, l.location, e.purpose, e.status,
                   l.id, l.code, l.name, l.status, l.access_requirement, e.responsible_person,
                   e.model, e.purchased_on::TEXT, e.accepted_on::TEXT, e.qualification_requirement
            FROM equipment e JOIN laboratories l ON l.id=e.laboratory_id
        ), target AS (
            SELECT *, COALESCE(NULLIF($3, '')::date,
                               (now() AT TIME ZONE 'Asia/Shanghai')::date) AS day
            FROM resources WHERE type=$1 AND id::text=$2
        ), owner AS (
            SELECT CASE WHEN $4='student' THEN $5::BIGINT END AS student_id,
                   CASE WHEN $4='teacher' THEN $5::BIGINT END AS local_account_id
        ), ignored_booking AS (
            SELECT b.id FROM reservations b CROSS JOIN owner o CROSS JOIN target r
            WHERE b.id=NULLIF($6,'')::BIGINT AND b.status='confirmed'
                  AND (b.student_id=o.student_id OR b.local_account_id=o.local_account_id)
                  AND ((r.type='laboratory' AND b.laboratory_id=r.id)
                       OR (r.type='equipment' AND b.equipment_id=r.id))
                  AND (b.booking_date+b.start_minute*interval '1 minute') AT TIME ZONE 'Asia/Shanghai'>now()
                  AND NOT EXISTS (SELECT 1 FROM usage_records u WHERE u.reservation_id=b.id)
        ), states AS (
            SELECT r.*, minute AS start_minute, minute+30 AS end_minute,
                (r.day + minute * interval '1 minute') AT TIME ZONE 'Asia/Shanghai' > now() AS future,
                CASE
                    WHEN r.laboratory_status='disabled' THEN '实验室已关闭'
                    WHEN r.status='disabled' THEN '设备已停用'
                    WHEN r.type='laboratory' AND EXISTS (
                        SELECT 1 FROM equipment e WHERE e.laboratory_id=r.laboratory_id AND e.status='disabled'
                    ) THEN '室内有停用设备，请联系管理员协调'
                    ELSE ''
                END AS disabled_reason,
                EXISTS (
                    SELECT 1 FROM laboratory_openings o
                    WHERE o.laboratory_id=r.laboratory_id AND o.opening_date=r.day
                          AND o.start_minute<=minute AND o.end_minute>=minute+30
                ) AND (r.type='laboratory' OR EXISTS (
                    SELECT 1 FROM equipment_openings o
                    WHERE o.equipment_id=r.id AND o.opening_date=r.day
                          AND o.start_minute<=minute AND o.end_minute>=minute+30
                )) AS opened,
                EXISTS (
                    SELECT 1 FROM reservations b CROSS JOIN owner o
                    WHERE b.booking_date=r.day AND b.status='confirmed'
                          AND b.start_minute<minute+30 AND b.end_minute>minute
                          AND (b.student_id=o.student_id OR b.local_account_id=o.local_account_id)
                          AND b.id NOT IN (SELECT id FROM ignored_booking)
                ) AS owner_occupied,
                EXISTS (
                    SELECT 1 FROM reservations b
                    LEFT JOIN equipment e ON e.id=b.equipment_id
                    WHERE b.booking_date=r.day AND b.status='confirmed'
                          AND b.start_minute<minute+30 AND b.end_minute>minute
                          AND b.id NOT IN (SELECT id FROM ignored_booking)
                          AND (b.laboratory_id=r.laboratory_id
                               OR (r.type='equipment' AND b.equipment_id=r.id)
                               OR (r.type='laboratory' AND e.laboratory_id=r.laboratory_id))
                ) AS occupied
            FROM target r CROSS JOIN generate_series(0, 1410, 30) AS minute
        )
        SELECT *, CASE WHEN disabled_reason<>'' THEN 'disabled'
                       WHEN NOT opened THEN 'not_open'
                       WHEN owner_occupied OR occupied THEN 'occupied'
                       ELSE 'free' END AS slot_status
        FROM states ORDER BY start_minute
    )SQL",
        [success](const drogon::orm::Result &rows) {
            if (rows.empty())
            {
                success(Json::Value());
                return;
            }
            const auto row = rows[0];
            Json::Value body;
            auto &resource = body["resource"];
            for (const auto key : {"type", "id", "code", "name", "location", "purpose", "status"})
                resource[key] = row[key].as<std::string>();
            resource["laboratory"]["id"] = row["laboratory_id"].as<std::string>();
            resource["laboratory"]["code"] = row["laboratory_code"].as<std::string>();
            resource["laboratory"]["name"] = row["laboratory_name"].as<std::string>();
            resource["laboratory"]["status"] = row["laboratory_status"].as<std::string>();
            for (const auto key : {"responsible_person", "model", "purchased_on", "accepted_on"})
                resource[key] = row[key].isNull() ? Json::Value() : Json::Value(row[key].as<std::string>());
            body["conditions"]["laboratory_access"] = row["access_requirement"].as<std::string>();
            body["conditions"]["equipment_qualification"] = row["qualification_requirement"].as<std::string>();
            body["date"] = row["day"].as<std::string>();
            body["timezone"] = "Asia/Shanghai";
            body["slots"] = Json::Value(Json::arrayValue);
            for (const auto &item : rows)
            {
                Json::Value slot;
                const auto start = item["start_minute"].as<int>();
                const auto end = item["end_minute"].as<int>();
                const auto state = item["slot_status"].as<std::string>();
                const auto future = item["future"].as<bool>();
                slot["start_minute"] = start;
                slot["end_minute"] = end;
                slot["start_time"] = clockTime(start);
                slot["end_time"] = clockTime(end);
                slot["status"] = state;
                slot["selectable"] = state == "free" && future;
                if (state == "disabled") slot["reason"] = item["disabled_reason"].as<std::string>();
                else if (state == "not_open") slot["reason"] = "未在实验室及资源开放时段内";
                else if (item["owner_occupied"].as<bool>()) slot["reason"] = "与您已有的预约重叠";
                else if (state == "occupied") slot["reason"] = "与有效整室或设备预约冲突";
                else if (!future) slot["reason"] = "时段已开始或已结束";
                else slot["reason"] = "";
                body["slots"].append(slot);
            }
            success(body);
        },
        [failure](const drogon::orm::DrogonDbException &) { failure(); }, type, id, date, role, userId, rescheduleId);
}
}
