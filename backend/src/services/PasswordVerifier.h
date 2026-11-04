#pragma once
#include <string>

namespace lab
{
bool verifyLocalPassword(const std::string &password, const std::string &saltHex,
                         const std::string &digestHex);
}
