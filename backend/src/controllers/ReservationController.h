#pragma once

#include <drogon/orm/DbClient.h>

namespace lab
{
void registerReservationController(const drogon::orm::DbClientPtr &database);
}
