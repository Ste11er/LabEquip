#pragma once

#include <drogon/orm/DbClient.h>

namespace lab
{
void registerResourceController(const drogon::orm::DbClientPtr &database);
}
