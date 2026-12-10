import { formatIdr, formatDate } from '../../utils/format'
import { Carousel } from '../ui/Carousel'

type AccountItem = {
  account_id: number
  name: string
  subtype: string
  kind: string
  balance: number
  type: 'ASSET' | 'LIABILITY'
}

export function AccountsCarousel({ accounts, asOf }: { accounts: AccountItem[]; asOf: string }) {
  if (accounts.length === 0) return null
  return (
    <section className="overview-carousel-section" aria-labelledby="overview-accounts-title">
      <header><h2 id="overview-accounts-title">Accounts</h2><p>Backend balances as of {formatDate(asOf)}</p></header>
      <Carousel label="Account balances" className="overview-account-carousel">
        {accounts.map((account) => (
          <article className={`overview-account-card ${account.type === 'LIABILITY' ? 'overview-account-liability' : 'overview-account-asset'}`} key={account.account_id}>
            <span>{account.subtype || account.kind}</span>
            <strong>{account.name}</strong>
            <b>{formatIdr(account.balance)}</b>
            <small>{account.type === 'LIABILITY' ? 'Outstanding / liability balance' : 'Asset / available balance context'}</small>
          </article>
        ))}
      </Carousel>
    </section>
  )
}
