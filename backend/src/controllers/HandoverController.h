#pragma once

#include <drogon/orm/DbClient.h>

namespace lab
{
void registerHandoverController(const drogon::orm::DbClientPtr &database);
}
