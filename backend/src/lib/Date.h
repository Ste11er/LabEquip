#pragma once

#include <cctype>
#include <chrono>
#include <string>

namespace lab
{
inline bool validDate(const std::string &date)
{
    if (date.size() != 10 || date[4] != '-' || date[7] != '-') return false;
    for (std::size_t i = 0; i < date.size(); ++i)
        if (i != 4 && i != 7 && !std::isdigit(static_cast<unsigned char>(date[i]))) return false;
    const auto year = std::stoi(date.substr(0, 4));
    const auto month = static_cast<unsigned>(std::stoi(date.substr(5, 2)));
    const auto day = static_cast<unsigned>(std::stoi(date.substr(8, 2)));
    return year >= 1 && std::chrono::year_month_day{
        std::chrono::year{year}, std::chrono::month{month}, std::chrono::day{day}}.ok();
}

inline bool validDateRange(const std::string &from, const std::string &to)
{
    return (from.empty() || validDate(from)) && (to.empty() || validDate(to)) &&
           (from.empty() || to.empty() || from <= to);
}
}
