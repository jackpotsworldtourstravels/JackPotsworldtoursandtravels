import type { ContactPayload } from '@/features/account/support';

import type { SoonService } from './catalog';

/** The subject the desk sees for a request from a coming-soon service page, e.g. "Cabs request". */
export function serviceRequestSubject(service: SoonService): string {
  return `${service.label} request`;
}

/**
 * A request for a service the app cannot book yet, sent to the desk by email (the website's contact channel, the
 * same one the flight quote uses). It says plainly that the app booked and charged nothing.
 */
export function buildServiceRequest(input: { service: SoonService; name: string; email: string; mobile?: string; details: string }): ContactPayload {
  const mobile = input.mobile?.trim();
  const lines = [
    `Please help me with ${input.service.label.toLowerCase()} (sent from the mobile app's ${input.service.label} page).`,
    '',
    'What I need:',
    input.details.trim(),
    '',
    `Name: ${input.name.trim()}`,
    `Email: ${input.email.trim()}`,
    ...(mobile ? [`Mobile: ${mobile}`] : []),
    '',
    `${input.service.label} can't be booked in the app yet; nothing was booked or charged.`,
  ];
  return { name: input.name.trim(), email: input.email.trim(), subject: serviceRequestSubject(input.service), message: lines.join('\n').slice(0, 5000) };
}
