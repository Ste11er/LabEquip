#include "controllers/HealthController.h"
#include "controllers/ArchiveController.h"
#include "controllers/ResourceController.h"
#include "controllers/ReservationController.h"
#include "controllers/StudentAuthController.h"
#include "controllers/UsageController.h"
#include "controllers/HandoverController.h"
#include "controllers/AcceptanceController.h"
#include "controllers/FaultController.h"

#include <drogon/drogon.h>
#include <cstdlib>
#include <iostream>

int main()
{
    const auto secret = std::getenv("LAB_AUTH_SECRET");
    const auto connection = std::getenv("LAB_DATABASE_URL");
    if (!secret || !*secret || !connection || !*connection)
    {
        std::cerr << "Set LAB_AUTH_SECRET and LAB_DATABASE_URL before starting the backend.\n";
        return 1;
    }
    auto database = drogon::orm::DbClient::newPgClient(connection, 2);
    database->setTimeout(5.0);
    const auto adapter = std::getenv("LAB_AUTH_ADAPTER_URL");
    lab::registerStudentAuthController(database, adapter ? adapter : "http://127.0.0.1:8081", secret);
    lab::registerHealthController();
    lab::registerArchiveController(database);
    lab::registerResourceController(database);
    lab::registerReservationController(database);
    lab::registerUsageController(database);
    lab::registerHandoverController(database);
    lab::registerAcceptanceController(database);
    lab::registerFaultController(database);
    drogon::app().enableSession(3600, drogon::Cookie::SameSite::kStrict, "LAB_SESSION")
        .setClientMaxBodySize(8 * 1024 * 1024)
        .addListener("127.0.0.1", 8080).run();
}
