export interface Student {
  id: string
  campus_id: string
  name: string
  role: 'student'
}

export interface LocalUser {
  id: string
  account: string
  name: string
  role: 'teacher' | 'administrator'
}

export type AuthenticatedUser = Student | LocalUser

export interface ManagedLab {
  id: string
  code: string
  name: string
}

export type LoginResult =
  | { status: 'authenticated'; user: AuthenticatedUser }
  | { status: 'mfa_required'; expires_in: number }
