import type { ReviewPerson } from '../types/acceptance'
import type { AdministratorOption } from '../types/archives'
import type { HistoryEvent } from '../types/history'
import {
  archiveActionLabels,
  archiveChanges,
  managerNames,
} from './archiveHistory'
import { faultActionLabels, faultClock } from './resourceFaults'
import { reviewActionLabels, reviewRoleLabels } from './usageAcceptance'

const cancellationLabels = {
  user: '本人取消',
  administrator: '管理员取消',
  system: '系统取消',
}

export function historyPerson(person: ReviewPerson | null): string {
  if (!person) return '人员未记录'
  return `${person.name} · ${reviewRoleLabels[person.role]} · ${person.account}`
}

export function historyAction(event: HistoryEvent): string {
  switch (event.kind) {
    case 'archive':
      return event.action === 'equipment' && !event.details.before
        ? '设备验收入库'
        : `${archiveActionLabels[event.action]}变更`
    case 'reservation':
      return event.action === 'scheduled' ? '预约时段' : '取消预约'
    case 'usage':
      return '开始使用'
    case 'handover':
      return '提交结束交接'
    case 'acceptance':
    case 'rectification':
      return reviewActionLabels[event.action]
    case 'fault':
    case 'repair':
      return faultActionLabels[event.action]
  }
}

interface HistoryFact {
  label: string
  value: string
}

export function relatedRecords(event: HistoryEvent): string[] {
  return [
    event.reservation_id && `预约 #${event.reservation_id}`,
    event.usage_id && `使用 #${event.usage_id}`,
    event.rectification_id && `整改 #${event.rectification_id}`,
    event.fault_id && `故障 #${event.fault_id}`,
  ].filter((record): record is string => Boolean(record))
}

export function historyFacts(
  event: HistoryEvent,
  administrators: AdministratorOption[],
): HistoryFact[] {
  const facts: HistoryFact[] = []
  function add(label: string, value?: string | null) {
    if (value) facts.push({ label, value })
  }
  switch (event.kind) {
    case 'archive': {
      const { before, after } = event.details
      if (event.action !== 'managers') return archiveChanges(before, after)
      add(
        '管理人员',
        `${managerNames(before, administrators)} → ${managerNames(after, administrators)}`,
      )
      break
    }
    case 'reservation':
      if (event.action === 'scheduled') {
        const {
          start_minute,
          end_minute,
          status,
          cancellation_source,
          cancellation_reason,
          purpose,
          participants,
        } = event.details
        add('预约时段', `${faultClock(start_minute)}—${faultClock(end_minute)}`)
        add('当前预约状态', status === 'confirmed' ? '已确认' : '已取消')
        if (status === 'cancelled') {
          if (cancellation_source)
            add('取消来源', cancellationLabels[cancellation_source])
          add('取消原因', cancellation_reason)
        }
        add('用途', purpose)
        add('其他参与者', participants?.map(historyPerson).join('、'))
      } else {
        const { source, reason } = event.details
        add('取消来源', source ? cancellationLabels[source] : '未记录')
        add('取消原因', reason)
      }
      break
    case 'usage':
      add('登记时间', event.details.recorded_at)
      add(
        '其他参与者',
        event.details.participants.map(historyPerson).join('、'),
      )
      for (const operator of event.details.operators)
        add(
          `操作人 · ${operator.equipment_name} · ${operator.equipment_code}`,
          historyPerson(operator),
        )
      break
    case 'handover': {
      const { ended_at, end_checks } = event.details
      add('交接状态', '待验收')
      add('实际结束时间', ended_at)
      if (end_checks) {
        add('设备状况', end_checks.equipment_condition)
        add('环境恢复', end_checks.environment_restoration)
        add('异常说明', end_checks.anomalies)
        add('物品交接', end_checks.item_handover)
        for (const check of end_checks.checks) {
          const value =
            typeof check.value === 'boolean'
              ? check.value
                ? '是'
                : '否'
              : check.value
          add(check.label, value ?? '未填写')
        }
      }
      break
    }
    case 'acceptance':
    case 'rectification': {
      const {
        description,
        opinion,
        result,
        assignee,
        previous_assignee,
        previous_result,
        issues,
        handover_completed,
      } = event.details
      if (event.action === 'accept' || handover_completed)
        add('交接状态', '交接完成')
      else if (event.action === 'rectify') add('交接状态', '整改中')
      if (event.action === 'assign' || event.action === 'recheck_fail')
        add('整改状态', '待处理')
      if (event.action === 'result') add('整改状态', '待复查')
      if (event.action === 'recheck_pass') add('整改状态', '已解决')
      add('整改问题', description)
      add('处理意见', opinion)
      if (previous_assignee) add('原责任人', historyPerson(previous_assignee))
      if (assignee) add('责任人', historyPerson(assignee))
      add('原处理结果', previous_result)
      add('处理结果', result)
      for (const issue of issues ?? [])
        add(
          '整改分派',
          `${issue.description} · 责任人 ${historyPerson(issue.assignee)}`,
        )
      break
    }
    case 'fault':
    case 'repair': {
      const {
        description,
        opinion,
        note,
        attachment_id,
        previous_status,
        cancel_reservation_ids,
        retain_reservation_ids,
        responsible_person,
        result,
        decision,
        resource_restored,
      } = event.details
      add('故障说明', description)
      add('处理意见', opinion)
      add('现场处置', note)
      if (attachment_id) add('照片编号', `#${attachment_id}`)
      if (event.action === 'disable') {
        add(
          '资源状态',
          previous_status === 'disabled' ? '已停用' : '正常 → 已停用',
        )
        add(
          '取消的预约',
          cancel_reservation_ids?.map((id) => `#${id}`).join('、'),
        )
        add(
          '保留的预约',
          retain_reservation_ids?.map((id) => `#${id}`).join('、'),
        )
      }
      if (event.action === 'repair') add('维修状态', '待复查')
      add('维修责任人', responsible_person)
      add('维修结果', result)
      if (decision) add('维修复查', decision === 'pass' ? '通过' : '不通过')
      if (resource_restored !== undefined)
        add('资源恢复', resource_restored ? '本次已恢复' : '继续停用')
      break
    }
  }
  return facts
}
