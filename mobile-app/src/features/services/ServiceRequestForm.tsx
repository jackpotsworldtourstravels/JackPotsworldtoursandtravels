import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { z } from 'zod';

import { engagementApi } from '@/api/endpoints/engagement';
import { isApiError } from '@/api/errors';
import { Banner, Button, TextField } from '@/components';
import { SUPPORT_EMAIL, SUPPORT_PHONE_DISPLAY } from '@/features/account/support';
import { useSingleFlight } from '@/hooks/useSingleFlight';
import { useAuth } from '@/providers/AuthProvider';
import { spacing } from '@/theme';

import type { SoonService } from './catalog';
import { buildServiceRequest } from './serviceRequest';

const requestSchema = z.object({
  name: z.string().trim().min(1, 'Tell us your name.').max(120, 'That is too long.'),
  email: z.email('Enter an email address we can reply to.'),
  details: z.string().trim().min(1, 'Tell us what you need.').max(3000, 'Please keep this under 3,000 characters.'),
});

/** The request a customer sends from a coming-soon service page. Prefilled for a signed-in customer. */
export function ServiceRequestForm({ service }: { service: SoonService }) {
  const { customer, status } = useAuth();
  const singleFlight = useSingleFlight();
  const registered = status === 'customer' && customer !== null;
  const [name, setName] = useState(registered ? (customer?.full_name ?? '') : '');
  const [email, setEmail] = useState(registered ? (customer?.email ?? '') : '');
  const [mobile, setMobile] = useState('');
  const [details, setDetails] = useState('');
  const [fieldErrors, setFieldErrors] = useState<{ name?: string; email?: string; details?: string }>({});
  const [sending, setSending] = useState(false);
  const [outcome, setOutcome] = useState<'sent' | 'failed' | 'unsure' | null>(null);

  const send = () =>
    singleFlight(async () => {
      const parsed = requestSchema.safeParse({ name, email: email.trim(), details });
      if (!parsed.success) {
        const flat = parsed.error.flatten().fieldErrors;
        setFieldErrors({ name: flat.name?.[0], email: flat.email?.[0], details: flat.details?.[0] });
        return;
      }
      setFieldErrors({});
      setSending(true);
      setOutcome(null);
      try {
        await engagementApi.sendContactMessage(buildServiceRequest({ service, name: parsed.data.name, email: parsed.data.email, mobile, details: parsed.data.details }));
        setOutcome('sent');
      } catch (e) {
        // A lost answer may still have been delivered; a refusal (rate limit, mail down) was not.
        const lost = isApiError(e) && (e.kind === 'network' || e.kind === 'timeout');
        setOutcome(lost ? 'unsure' : 'failed');
      } finally {
        setSending(false);
      }
    });

  if (outcome === 'sent') {
    return <Banner tone="success" message={`We’ve sent your request to our team. They will reply to ${email.trim()}. Nothing has been booked or charged.`} />;
  }

  return (
    <View style={styles.stack}>
      <TextField
        label="What do you need?"
        value={details}
        onChangeText={setDetails}
        error={fieldErrors.details}
        helper="Dates, from and to, and how many people"
        multiline
        textAlignVertical="top"
      />
      <TextField label="Your name" value={name} onChangeText={setName} error={fieldErrors.name} autoComplete="name" />
      <TextField
        label="Email we can reply to"
        value={email}
        onChangeText={setEmail}
        error={fieldErrors.email}
        keyboardType="email-address"
        autoCapitalize="none"
        autoCorrect={false}
        autoComplete="email"
      />
      <TextField label="Mobile number (optional)" value={mobile} onChangeText={setMobile} keyboardType="phone-pad" autoComplete="tel" />
      {outcome === 'failed' ? (
        <Banner tone="error" message={`We couldn’t send that just now. Please try again in a moment, or call ${SUPPORT_PHONE_DISPLAY} or email ${SUPPORT_EMAIL}.`} />
      ) : null}
      {outcome === 'unsure' ? (
        <Banner tone="warning" message="We couldn’t confirm that your request reached us. It may already have, so check your email for our reply before sending it again." />
      ) : null}
      <Button title={service.action} loading={sending} onPress={() => void send()} />
    </View>
  );
}

const styles = StyleSheet.create({
  stack: { gap: spacing.s3 },
});
