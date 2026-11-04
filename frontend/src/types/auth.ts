export interface Student {
  id: string
  campus_id: string
  name: string
  role: 'student'
}

export type LoginResult =
  | { status: 'authenticated'; user: Student }
  | { status: 'mfa_required'; expires_in: number }
