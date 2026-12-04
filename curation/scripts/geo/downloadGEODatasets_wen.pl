#!/usr/bin/env perl

use LWP::Simple;
use Getopt::Long;


my ($species);


GetOptions (
	    "species:s"       => \$species,
	   );



my %species = (
	       elegans => 'Caenorhabditis elegans',
	       briggsae => 'Caenorhabditis briggsae',
	       remanei => 'Caenorhabditis remanei',
	       japonica => 'Caenorhabditis japonica',
	       brenneri => 'Caenorhabditis brenneri',
	       brugia => 'Brugia malayi',
	       ovolvulus => 'Onchocerca volvulus',
	       tmuris => 'Trichuris muris',
	       sratti => 'Strongyloides ratti',
	       pristionchus => 'Pristionchus pacificus',
	       ttrichiura => 'Trichuris trichiura',
	       
);


#open output file for writing
open(OUT, ">GEO_entries.csv") || die "Can't open file!\n";
print OUT "GSE Study\tGPL Platform\tSRA Study\tSpecies\tPubMed ID\tWormBase Paper ID\tTitle\tSummary\n";

my %wbpapers = get_WBPaper();



my @species_list;
if (!defined $species || $species eq '' || $species eq 'all') {
  @species_list = keys %species;
} else {
  @species_list = ($species);
}

foreach $species (@species_list) {

  # convert species to full Linnean binomial name
  $species = $species{$species};
  
  #assemble the esearch URL
  my $base = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/';
  my $email = '&email=wen@wormbase.org';
  my $tool = '&tool=GEO_GPL_GSE_Study_Pubmed.pl';
  my $query = "esearch.fcgi?db=gds&term=${species}[organism]&usehistory=y";
  my $url = $base . $query . $tool . $email;
  print "Search URL: $url\n";
  
  #post the esearch URL
  my $output = get($url);

  #parse WebEnv and QueryKey
  my $web = $1 if ($output =~ /<WebEnv>(\S+)<\/WebEnv>/);
  my $key = $1 if ($output =~ /<QueryKey>(\d+)<\/QueryKey>/);
  my $count = $1 if ($output =~ /<Count>(\d+)<\/Count>/);
  
  
  #assemble the esummary URL
  $query = "esummary.fcgi?db=gds&query_key=$key&WebEnv=$web";
  
  
  #retrieve data in batches of 500
  $retmax = 500;
  for ($retstart = 0; $retstart < $count; $retstart += $retmax) {
    my $esummary_url = $base . $query . $tool . $email;
    $esummary_url .= "&retstart=$retstart";
    $esummary_url .= "&retmax=$retmax&rettype=fasta&retmode=text";
    $esummary_out = get($esummary_url);

    print "$esummary_out\n";
     
    sleep 1;
    
    # extract the required fields
    my $GSE_entry = 0;
    my $GSE_title = 0;
    my $GSE_summary = 0;
    my $GPL_entry = 0;
    my $SRA_study_next = 0;
    my $SRA_study = '.';
    my $Pubmed_id_next = 0;
    my $Pubmed_id = '.';
    foreach my $line (split /\n/, $esummary_out) {
      if ($line =~ /<\/DocSum>/) { # end of an entry
	if ($GSE_entry =~ /^GSE\d+/) {
	  my $wbpaper = '.';
	  if (exists $wbpapers{$Pubmed_id}) {$wbpaper = $wbpapers{$Pubmed_id}}
	  #print "$GSE_entry\t$GPL_entry\t$SRA_study\t$species\t$Pubmed_id\t$wbpaper\n";
	  #print "GSE_title: $GSE_title\n";
	  print OUT "$GSE_entry\t$GPL_entry\t$SRA_study\t$species\t$Pubmed_id\t$wbpaper\t$GSE_title\t$GSE_summary\n";
	}
	$GSE_entry = 0; # reset the flags for the next entry
	$GPL_entry = 0;
	$GSE_title = 0;
        $GSE_summary = 0;
	$SRA_study_next = 0;
	$SRA_study = '.';
	$Pubmed_id_next = 0;
	$Pubmed_id = '.';
      } elsif ($line =~ /<Item Name=\"Accession\" Type=\"String\">(\S+)<\/Item>/) {
	if ($GSE_entry eq '0') {$GSE_entry = $1} # the first Accession line holds the ID of this entry
      } elsif ($line =~ /<Item Name=\"title\" Type=\"String\">(.+)<\/Item>/) {
	  #print "Found the title: $line\n";
	  #$GSE_title = $1;
	  if ($GSE_title eq '0') {$GSE_title = $1;} # the first title line hold title of this dataset
	  #print "GSE_title: $GSE_title\n";
      } elsif ($line =~ /<Item Name=\"summary\" Type=\"String\">(.+)<\/Item>/) {
	  #$GSE_summary = $1;
	  if ($GSE_summary eq '0') {$GSE_summary = $1} # the first summary line hole summary of this dataset
      } elsif ($line =~ /<Item Name=\"GPL\" Type=\"String\">(\S+)<\/Item>/) {
	$GPL_entry = 'GPL' . join(';GPL', (split /;/,$1));
      } elsif ($SRA_study_next == 1) {
	if ($line =~ /<Item Name=\"TargetObject\" Type=\"String\">(\S+)<\/Item>/) {
	  $SRA_study = $1;
	}
	$SRA_study_next = 0;
      } elsif ($line =~ /<Item Name=\"RelationType\" Type=\"String\">SRA<\/Item>/) {
	$SRA_study_next = 1;
      } elsif ($Pubmed_id_next == 1) {
	if ($line =~ /<Item Name=\"int\" Type=\"Integer\">(\d+)<\/Item>/) {
	  $Pubmed_id = $1;
	}
	$Pubmed_id_next = 0;
      } elsif ($line =~ /<Item Name=\"PubMedIds\" Type=\"List\">/) {
	$Pubmed_id_next = 1;
	  }
      
    }
  }
}
close OUT;





####################################################

sub get_WBPaper {
  
  my $url = "http://tazendra.caltech.edu/~azurebrd/cgi-bin/forms/generic.cgi?action=WpaXref";
 
  my $wbpapers = get($url);
#  open (DATA, "wget -q -O - '$query' |") || die("RNASeq: Can't get information on PubMed xrefs in get_WBPaper()\n");

  my %wbpaper;
  foreach my $line (split /\n/, $wbpapers) {

#WBPaper00000044        cgc44
#WBPaper00000044        doi10.1163/187529267X00058
#WBPaper00000045        cgc45
#WBPaper00000045        doi10.1007/BF01896577
#WBPaper00000045        pmid5800143
#WBPaper00000046        cgc46
#WBPaper00000046        pmid19322369
    my ($wbpaper, $pubmed) = split /\s+/, $line;
    if ($pubmed =~ /pmid(\d+)/) { # ignore anything that is not a PubMed ID
      $wbpaper{$1} = $wbpaper;
    }
  }
#  close(DATA);

  return %wbpaper;
}
