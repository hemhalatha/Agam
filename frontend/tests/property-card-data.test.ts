import assert from 'node:assert/strict'
import { test } from 'node:test'
import { getPropertyNarrative, mapPropertyCardData } from '../src/lib/property-card-data.ts'
import type { PropertyListing } from '../src/lib/wishlist-api.ts'

const sourceUrl = 'https://portal.example/property/kamalam-pleasant'

function evidence(quote: string) {
  return { source_url: sourceUrl, quote }
}

test('maps a complete candidate to its source title, price, and sourced specifications', () => {
  const property: PropertyListing = {
    title: 'Kamalam Pleasanta Porur Chennai',
    url: sourceUrl,
    summary: '# Kamalam Pleasanta, Porur, Chennai\n3 BHK Apartment for sale.',
    verification_status: 'verified',
    details: {
      bhk: '3 BHK',
      property_type: 'Apartment',
      area: '1,250 sqft built-up area',
      exact_location: 'Porur, Chennai',
      transaction_type: 'Sale',
      price: '₹1.2 Cr',
      field_evidence: {
        bhk: evidence('3 BHK'),
        property_type: evidence('Apartment'),
        area: evidence('1,250 sqft built-up area'),
        exact_location: evidence('Porur, Chennai'),
        transaction_type: evidence('for sale'),
        price: evidence('₹1.2 Cr'),
      },
    },
  }

  const card = mapPropertyCardData(property)

  assert.equal(card.title, 'Kamalam Pleasanta, Porur, Chennai')
  assert.equal(card.price, '₹1.2 Cr')
  assert.equal(card.priceLabel, 'Asking price')
  assert.deepEqual(card.facts.map(({ field, value }) => [field, value]), [
    ['bhk', '3 BHK'],
    ['property_type', 'Apartment'],
    ['area', '1,250 sqft built-up area'],
    ['exact_location', 'Porur, Chennai'],
    ['transaction_type', 'Sale'],
  ])
})

test('uses an explicit portal heading when the API title is a PDP URL slug and hides only unavailable fields', () => {
  const property: PropertyListing = {
    title: 'kamalam pleasanta porur chennai pdpid 12345678',
    url: 'https://portal.example/property/kamalam-pleasanta-porur-pdpid-12345678',
    summary: 'kamalam pleasanta porur chennai pdpid 12345678\n# Kamalam Pleasanta\n2 BHK flat in Porur, Chennai.',
    verification_status: 'unverified',
    details: {
      bhk: '2 BHK',
      area: '1,000 sqft',
      exact_location: 'Porur, Chennai',
      price: '₹80 Lakh',
      transaction_type: 'Sale',
      field_evidence: {
        bhk: evidence('2 BHK'),
        area: { ...evidence(''), quote: '' },
        exact_location: evidence('Porur, Chennai'),
        price: evidence(''),
        transaction_type: evidence(''),
      },
    },
  }

  const card = mapPropertyCardData(property)

  assert.equal(card.title, 'Kamalam Pleasanta')
  assert.equal(card.price, '₹80 Lakh')
  assert.deepEqual(card.facts.map(({ field }) => field), [
    'bhk',
    'area',
    'exact_location',
    'transaction_type',
  ])
  assert.equal(JSON.stringify(card).includes('12345678'), false)
  assert.equal(JSON.stringify(card).includes('Needs verification'), false)
})

test('maps portal-extracted card details even when per-field quotes are absent', () => {
  const card = mapPropertyCardData({
    title: 'Kamalam Pleasanta, Porur, Chennai',
    url: sourceUrl,
    summary: '2 BHK apartment for sale. Ready to Move.',
    details: {
      bhk: '2 BHK',
      property_type: 'Apartment',
      area: '980 sqft built-up area',
      exact_location: 'Porur, Chennai',
      transaction_type: 'Sale',
      price: '₹80 Lakh',
      furnishing: 'Ready to Move',
    },
  })

  assert.equal(card.title, 'Kamalam Pleasanta, Porur, Chennai')
  assert.equal(card.price, '₹80 Lakh')
  assert.equal(card.status, 'Ready to Move')
  assert.deepEqual(card.facts.map(({ field, value }) => [field, value]), [
    ['bhk', '2 BHK'],
    ['property_type', 'Apartment'],
    ['area', '980 sqft built-up area'],
    ['exact_location', 'Porur, Chennai'],
    ['transaction_type', 'Sale'],
  ])
  assert.deepEqual(card.evidence, [])
})

test('keeps a partially populated card visible without placeholders or generic headings', () => {
  const card = mapPropertyCardData({
    title: 'listingid 987654',
    url: sourceUrl,
    summary: '# Galaxy Homes\n2 BHK apartment in Porur.',
    details: {
      bhk: '2 BHK',
      property_type: 'Overall',
      exact_location: null,
      price: 'Price not confirmed',
      field_evidence: {},
    },
  })

  assert.equal(card.title, 'Galaxy Homes')
  assert.equal(card.price, undefined)
  assert.equal(card.status, undefined)
  assert.deepEqual(card.facts.map(({ field, value }) => [field, value]), [
    ['bhk', '2 BHK'],
  ])
})

test('does not substitute a URL slug when no portal title can be identified', () => {
  const card = mapPropertyCardData({
    title: 'kamalam pleasanta porur chennai pdpid 12345678',
    url: 'https://portal.example/property/kamalam-pleasanta-porur-pdpid-12345678',
    summary: 'Available immediately in Porur, Chennai with quick access to the main road.',
  })

  assert.equal(card.title, undefined)
  assert.deepEqual(card.facts, [])
  assert.equal(card.price, undefined)
})

test('hides duplicated backend listing prose when property cards are present', () => {
  const text = 'I noted your budget.\n\nHere are 2 verified individual listings.\n- House title — Price not confirmed'
  assert.equal(getPropertyNarrative(text, true), 'I noted your budget.')
  assert.equal(
    getPropertyNarrative('I noted your budget. I found 1 individual candidates. Price not confirmed.', true),
    'I noted your budget.',
  )
  assert.equal(getPropertyNarrative(text, false), text)
})
