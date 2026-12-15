"""Provision a teacher or administrator using psql and a hidden password prompt."""

import argparse
import getpass
import hashlib
import os
import secrets
import subprocess

ITERATIONS = 600_000


def password_fields(password):
    encoded = password.encode('utf-8')
    if not 8 <= len(encoded) <= 1024:
        raise ValueError('密码须为 8—1024 个 UTF-8 字节。')
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', encoded, salt, ITERATIONS)
    return salt.hex(), digest.hex()


def sql_literal(value):
    return "'" + value.replace("'", "''") + "'"


def provision_sql(account, name, role, password, labs):
    if not account.strip() or not name.strip():
        raise ValueError('账号和姓名不能为空。')
    if role not in ('teacher', 'administrator', 'platform_administrator'):
        raise ValueError('请选择教师、实验室管理员或平台管理员角色。')
    if labs and role != 'administrator':
        raise ValueError('仅实验室管理员需要指定管理实验室。')
    platform_admin = role == 'platform_administrator'
    stored_role = 'administrator' if platform_admin else role
    salt, digest = password_fields(password)
    values = ', '.join(sql_literal(v) for v in (account.strip(), name.strip(), stored_role, salt, digest))
    statements = ['BEGIN;', 'SET LOCAL standard_conforming_strings = on;',
                  f'INSERT INTO local_accounts(account, name, role, password_salt, password_hash, platform_admin) VALUES ({values}, {str(platform_admin).lower()});']
    for lab in dict.fromkeys(labs):
        statements.append(
            'INSERT INTO administrator_labs(account_id, lab_id) VALUES ('
            f'(SELECT id FROM local_accounts WHERE account={sql_literal(account.strip())}), '
            f'(SELECT id FROM laboratories WHERE code={sql_literal(lab)}));'
        )
    return '\n'.join(statements + ['COMMIT;'])


def main():
    parser = argparse.ArgumentParser(description='预建本地教师或管理员账号，不覆盖已有账号。')
    parser.add_argument('--account', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--role', choices=('teacher', 'administrator', 'platform_administrator'), required=True)
    parser.add_argument('--lab', action='append', default=[], help='已存在的实验室编号，可重复传入')
    args = parser.parse_args()
    connection = os.environ.get('LAB_DATABASE_URL')
    if not connection:
        parser.error('请先设置 LAB_DATABASE_URL。')
    password = getpass.getpass('密码：')
    if password != getpass.getpass('再次输入密码：'):
        parser.error('两次输入的密码不一致。')
    try:
        query = provision_sql(args.account, args.name, args.role, password, args.lab)
    except ValueError as error:
        parser.error(str(error))
    password = None
    result = subprocess.run(['psql', connection, '-X', '-v', 'ON_ERROR_STOP=1'],
                            input=query, text=True, capture_output=True)
    if result.returncode:
        raise SystemExit('创建失败：请检查数据库连接、账号是否重复以及实验室编号是否存在。事务已回滚。')
    print('账号已创建。')


if __name__ == '__main__':
    main()
