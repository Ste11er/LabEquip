#include "PasswordVerifier.h"

#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <array>

namespace lab
{
namespace
{
int nibble(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

template <size_t N>
bool decode(const std::string &hex, std::array<unsigned char, N> &bytes)
{
    if (hex.size() != N * 2) return false;
    for (size_t i = 0; i < N; ++i)
    {
        int high = nibble(hex[i * 2]), low = nibble(hex[i * 2 + 1]);
        if (high < 0 || low < 0) return false;
        bytes[i] = static_cast<unsigned char>(high * 16 + low);
    }
    return true;
}
}

bool verifyLocalPassword(const std::string &password, const std::string &saltHex,
                         const std::string &digestHex)
{
    std::array<unsigned char, 16> salt{};
    std::array<unsigned char, 32> expected{}, actual{};
    if (password.empty() || password.size() > 1024 || !decode(saltHex, salt) ||
        !decode(digestHex, expected)) return false;
    const auto ok = PKCS5_PBKDF2_HMAC(password.data(), static_cast<int>(password.size()),
                                    salt.data(), static_cast<int>(salt.size()), 600000,
                                    EVP_sha256(), static_cast<int>(actual.size()), actual.data());
    return ok == 1 && CRYPTO_memcmp(actual.data(), expected.data(), actual.size()) == 0;
}
}
